-- ============================================================================
-- PHASE 2 ADDITIVE MIGRATION: attempt_history_logs + record_attempt_atomic
-- Non-destructive: creates new objects only; does NOT alter, truncate, or drop
-- any existing tables, columns, constraints, or rows.
-- Safe to re-run (idempotent).
-- ============================================================================

BEGIN;

-- 1. New append-only table storing every accepted practice attempt
-- Note: patient_uid uses TEXT without a hard FK to profiles because live
-- public.attempts contains historical UIDs without a profiles row.
CREATE TABLE IF NOT EXISTS public.attempt_history_logs (
    id                   BIGSERIAL PRIMARY KEY,
    patient_uid          TEXT NOT NULL,
    item_id              TEXT NOT NULL,
    alphabet_name        TEXT NOT NULL,
    level_key            TEXT NOT NULL,
    score                INTEGER NOT NULL CHECK (score >= 0 AND score <= 100),
    passed               BOOLEAN GENERATED ALWAYS AS (score >= 70) STORED,
    client_timestamp     TIMESTAMPTZ NULL,
    tz_offset_minutes    INTEGER NOT NULL DEFAULT 0,
    iana_timezone        TEXT NULL,
    effective_local_date DATE NOT NULL,
    idempotency_key      TEXT NULL,
    source               TEXT NOT NULL DEFAULT 'live',
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Indexes for fast period queries & retry deduplication
CREATE UNIQUE INDEX IF NOT EXISTS uq_attempt_history_logs_patient_idempotency
    ON public.attempt_history_logs (patient_uid, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_attempt_history_logs_patient_date
    ON public.attempt_history_logs (patient_uid, effective_local_date, created_at);

CREATE INDEX IF NOT EXISTS idx_attempt_history_logs_patient_source
    ON public.attempt_history_logs (patient_uid, source);

-- 3. Row-Level Security (service_role bypasses RLS; users can read own rows)
ALTER TABLE public.attempt_history_logs ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'attempt_history_logs'
          AND policyname = 'attempt_history_logs_select_own'
    ) THEN
        CREATE POLICY attempt_history_logs_select_own
            ON public.attempt_history_logs
            FOR SELECT
            USING (auth.uid()::text = patient_uid);
    END IF;
END $$;

-- 4. Atomic PostgreSQL RPC: records attempt_history_logs + best-score attempts
--    + first-time-pass progress_events in a single ACID transaction.
CREATE OR REPLACE FUNCTION public.record_attempt_atomic(
    p_patient_uid         TEXT,
    p_item_id             TEXT,
    p_alphabet_name       TEXT,
    p_level_key           TEXT,
    p_score               INTEGER,
    p_client_timestamp    TIMESTAMPTZ DEFAULT NULL,
    p_tz_offset_minutes   INTEGER DEFAULT 0,
    p_iana_timezone       TEXT DEFAULT NULL,
    p_effective_local_date DATE DEFAULT NULL,
    p_idempotency_key     TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_now              TIMESTAMPTZ := NOW();
    v_event_ts         TIMESTAMPTZ := COALESCE(p_client_timestamp, v_now);
    v_local_date       DATE;
    v_existing_log_id  BIGINT;
    v_existing_att     public.attempts%ROWTYPE;
    v_saved_att        public.attempts%ROWTYPE;
    v_prev_score       INTEGER := 0;
    v_improved         BOOLEAN := FALSE;
    v_first_time_pass  BOOLEAN := FALSE;
    v_progress_earned  INTEGER := 0;
    v_clean_idem_key   TEXT := NULLIF(BTRIM(COALESCE(p_idempotency_key, '')), '');
BEGIN
    -- Serialize concurrent requests / retries for the same (patient, item)
    PERFORM pg_advisory_xact_lock(
        hashtext(p_patient_uid || ':' || p_item_id || ':' || p_alphabet_name || ':' || p_level_key)
    );

    -- Resolve local calendar date for fixed week/month grouping
    IF p_effective_local_date IS NOT NULL THEN
        v_local_date := p_effective_local_date;
    ELSIF p_iana_timezone IS NOT NULL AND BTRIM(p_iana_timezone) <> '' THEN
        BEGIN
            v_local_date := (v_event_ts AT TIME ZONE BTRIM(p_iana_timezone))::DATE;
        EXCEPTION WHEN OTHERS THEN
            v_local_date := (v_event_ts + MAKE_INTERVAL(mins => COALESCE(p_tz_offset_minutes, 0)))::DATE;
        END;
    ELSE
        v_local_date := (v_event_ts + MAKE_INTERVAL(mins => COALESCE(p_tz_offset_minutes, 0)))::DATE;
    END IF;

    -- Idempotency guard: if this exact client attempt already succeeded, return deduplicated result
    IF v_clean_idem_key IS NOT NULL THEN
        SELECT id INTO v_existing_log_id
        FROM public.attempt_history_logs
        WHERE patient_uid = p_patient_uid
          AND idempotency_key = v_clean_idem_key
        LIMIT 1;

        IF v_existing_log_id IS NOT NULL THEN
            SELECT * INTO v_existing_att
            FROM public.attempts
            WHERE patient_uid = p_patient_uid
              AND item_id = p_item_id
              AND alphabet_name = p_alphabet_name
              AND level_key = p_level_key
            ORDER BY score DESC, id ASC
            LIMIT 1;

            RETURN jsonb_build_object(
                'deduplicated', TRUE,
                'log_id', v_existing_log_id,
                'effective_local_date', v_local_date,
                'improved', FALSE,
                'first_time_pass', FALSE,
                'progress_earned', 0,
                'attempt', COALESCE(
                    to_jsonb(v_existing_att),
                    jsonb_build_object(
                        'id', 0,
                        'patient_uid', p_patient_uid,
                        'item_id', p_item_id,
                        'alphabet_name', p_alphabet_name,
                        'level_key', p_level_key,
                        'score', p_score,
                        'attempted_at', v_event_ts
                    )
                )
            );
        END IF;
    END IF;

    -- Always append to attempt_history_logs (including retries / equal / lower scores)
    INSERT INTO public.attempt_history_logs (
        patient_uid, item_id, alphabet_name, level_key, score,
        client_timestamp, tz_offset_minutes, iana_timezone,
        effective_local_date, idempotency_key, source, created_at
    )
    VALUES (
        p_patient_uid, p_item_id, p_alphabet_name, p_level_key, p_score,
        p_client_timestamp, COALESCE(p_tz_offset_minutes, 0), NULLIF(BTRIM(COALESCE(p_iana_timezone, '')), ''),
        v_local_date, v_clean_idem_key, 'live', v_now
    )
    RETURNING id INTO v_existing_log_id;

    -- Preserve exact best-score semantics on public.attempts
    SELECT * INTO v_existing_att
    FROM public.attempts
    WHERE patient_uid = p_patient_uid
      AND item_id = p_item_id
      AND alphabet_name = p_alphabet_name
      AND level_key = p_level_key
    ORDER BY score DESC, id ASC
    LIMIT 1;

    IF NOT FOUND THEN
        INSERT INTO public.attempts (
            patient_uid, item_id, alphabet_name, level_key, score, attempted_at
        )
        VALUES (
            p_patient_uid, p_item_id, p_alphabet_name, p_level_key, p_score, v_event_ts
        )
        RETURNING * INTO v_saved_att;

        v_improved := TRUE;
        v_progress_earned := p_score;

        IF p_score >= 70 THEN
            v_first_time_pass := TRUE;
            INSERT INTO public.progress_events (
                patient_uid, item_id, alphabet_name, level_key,
                previous_score, new_score, progress_earned, earned_at
            )
            VALUES (
                p_patient_uid, p_item_id, p_alphabet_name, p_level_key,
                0, p_score, p_score, v_event_ts
            );
        END IF;
    ELSE
        v_prev_score := COALESCE(v_existing_att.score, 0);

        IF p_score > v_prev_score THEN
            v_progress_earned := p_score - v_prev_score;
            UPDATE public.attempts
            SET score = p_score,
                attempted_at = v_event_ts
            WHERE id = v_existing_att.id
            RETURNING * INTO v_saved_att;

            v_improved := TRUE;

            IF v_prev_score < 70 AND p_score >= 70 THEN
                v_first_time_pass := TRUE;
                INSERT INTO public.progress_events (
                    patient_uid, item_id, alphabet_name, level_key,
                    previous_score, new_score, progress_earned, earned_at
                )
                VALUES (
                    p_patient_uid, p_item_id, p_alphabet_name, p_level_key,
                    v_prev_score, p_score, v_progress_earned, v_event_ts
                );
            END IF;
        ELSE
            v_saved_att := v_existing_att;
            v_improved := FALSE;
            v_progress_earned := 0;
        END IF;
    END IF;

    RETURN jsonb_build_object(
        'deduplicated', FALSE,
        'log_id', v_existing_log_id,
        'effective_local_date', v_local_date,
        'improved', v_improved,
        'first_time_pass', v_first_time_pass,
        'progress_earned', v_progress_earned,
        'attempt', to_jsonb(v_saved_att)
    );
END;
$$;

-- Supabase grants EXECUTE on new public functions to anon / authenticated
-- explicitly, so revoking from PUBLIC alone is not enough: without this,
-- anyone with the public anon key could write attempts for any child.
REVOKE ALL ON FUNCTION public.record_attempt_atomic(
    TEXT, TEXT, TEXT, TEXT, INTEGER, TIMESTAMPTZ, INTEGER, TEXT, DATE, TEXT
) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_attempt_atomic(
    TEXT, TEXT, TEXT, TEXT, INTEGER, TIMESTAMPTZ, INTEGER, TEXT, DATE, TEXT
) TO service_role;

-- 5. Safe, idempotent backfill from existing public.attempts (non-destructive)
INSERT INTO public.attempt_history_logs (
    patient_uid, item_id, alphabet_name, level_key, score,
    client_timestamp, tz_offset_minutes, iana_timezone,
    effective_local_date, idempotency_key, source, created_at
)
SELECT
    a.patient_uid,
    a.item_id,
    a.alphabet_name,
    a.level_key,
    a.score,
    a.attempted_at,
    -- Users are in Pakistan: date old attempts by local time, so practice
    -- between 00:00 and 05:00 isn't put on the previous day.
    300,
    'Asia/Karachi',
    COALESCE(
        (COALESCE(a.attempted_at, a.created_at) AT TIME ZONE 'Asia/Karachi')::DATE,
        (NOW() AT TIME ZONE 'Asia/Karachi')::DATE
    ),
    'backfill_attempt_' || a.id::TEXT,
    'backfill_best_attempt',
    COALESCE(a.attempted_at, a.created_at, NOW())
FROM public.attempts a
-- Only items with no history at all. After go-live every attempt gets a
-- live log row, so re-running this file must not copy them again (that
-- doubled "practised" counts and skewed accuracy).
WHERE NOT EXISTS (
    SELECT 1
    FROM public.attempt_history_logs h
    WHERE h.patient_uid = a.patient_uid
      AND h.item_id = a.item_id
      AND h.alphabet_name = a.alphabet_name
      AND h.level_key = a.level_key
);

COMMIT;
