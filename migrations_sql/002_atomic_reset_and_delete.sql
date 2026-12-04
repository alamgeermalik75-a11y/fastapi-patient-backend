-- ============================================================================
-- ATOMIC RESET PROGRESS & DELETE PROFILE MIGRATION (Additive RPCs Only)
-- Prepared for user review — DO NOT modify existing tables/columns/rows.
-- Ensures reset_progress and delete_profile execute inside single ACID
-- PostgreSQL transactions so partial failures roll back completely.
-- ============================================================================

BEGIN;

-- 1. Atomic Reset Progress RPC
-- Clears only progress data for the authenticated patient UID:
--   attempt_history_logs, attempts, progress_events, and resets focus_sound.
-- Preserves profiles, notifications, appointments, patients, and users.
CREATE OR REPLACE FUNCTION public.reset_patient_progress_atomic(
    p_patient_uid TEXT
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_uid              TEXT := NULLIF(BTRIM(COALESCE(p_patient_uid, '')), '');
    v_logs_deleted     INTEGER := 0;
    v_attempts_deleted INTEGER := 0;
    v_events_deleted   INTEGER := 0;
    v_focus_reset      INTEGER := 0;
BEGIN
    IF v_uid IS NULL THEN
        RAISE EXCEPTION 'Authenticated patient_uid is required';
    END IF;

    DELETE FROM public.attempt_history_logs
    WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_logs_deleted = ROW_COUNT;

    DELETE FROM public.attempts
    WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_attempts_deleted = ROW_COUNT;

    DELETE FROM public.progress_events
    WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_events_deleted = ROW_COUNT;

    UPDATE public.focus_sound
    SET alphabet_name = 'bay',
        sound = 'ب',
        progress = 0.0,
        updated_at = NOW()
    WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_focus_reset = ROW_COUNT;

    RETURN jsonb_build_object(
        'status', 'success',
        'patient_uid', v_uid,
        'attempt_history_logs_deleted', v_logs_deleted,
        'attempts_deleted', v_attempts_deleted,
        'progress_events_deleted', v_events_deleted,
        'focus_sound_reset', v_focus_reset
    );
END;
$$;

REVOKE ALL ON FUNCTION public.reset_patient_progress_atomic(TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.reset_patient_progress_atomic(TEXT) TO service_role;


-- 2. Atomic Delete Profile RPC
-- Deletes all patient-owned data across every related table inside ONE
-- PostgreSQL transaction. Child tables are deleted before parent tables.
-- auth_tokens / refresh_sessions / users use UUID PK/FK in Supabase, so they
-- are deleted only when v_uid is a valid UUID (safely supporting legacy text UIDs).
CREATE OR REPLACE FUNCTION public.delete_patient_profile_atomic(
    p_patient_uid TEXT
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_uid                   TEXT := NULLIF(BTRIM(COALESCE(p_patient_uid, '')), '');
    v_logs_deleted          INTEGER := 0;
    v_attempts_deleted      INTEGER := 0;
    v_events_deleted        INTEGER := 0;
    v_focus_deleted         INTEGER := 0;
    v_notifications_deleted INTEGER := 0;
    v_requests_deleted      INTEGER := 0;
    v_patients_deleted      INTEGER := 0;
    v_appointments_deleted  INTEGER := 0;
    v_ratings_deleted       INTEGER := 0;
    v_profiles_deleted      INTEGER := 0;
    v_users_deleted         INTEGER := 0;
BEGIN
    IF v_uid IS NULL THEN
        RAISE EXCEPTION 'Authenticated patient_uid is required';
    END IF;

    DELETE FROM public.attempt_history_logs WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_logs_deleted = ROW_COUNT;

    DELETE FROM public.attempts WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_attempts_deleted = ROW_COUNT;

    DELETE FROM public.progress_events WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_events_deleted = ROW_COUNT;

    DELETE FROM public.focus_sound WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_focus_deleted = ROW_COUNT;

    DELETE FROM public.notifications WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_notifications_deleted = ROW_COUNT;

    DELETE FROM public.patient_requests WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_requests_deleted = ROW_COUNT;

    DELETE FROM public.patients WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_patients_deleted = ROW_COUNT;

    DELETE FROM public.appointments WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_appointments_deleted = ROW_COUNT;

    DELETE FROM public.ratings WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_ratings_deleted = ROW_COUNT;

    DELETE FROM public.profiles WHERE patient_uid = v_uid;
    GET DIAGNOSTICS v_profiles_deleted = ROW_COUNT;

    IF v_uid ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
        DELETE FROM public.auth_tokens WHERE user_id = v_uid::uuid;
        DELETE FROM public.refresh_sessions WHERE user_id = v_uid::uuid;
        DELETE FROM public.users WHERE id = v_uid::uuid;
        GET DIAGNOSTICS v_users_deleted = ROW_COUNT;
    END IF;

    RETURN jsonb_build_object(
        'status', 'success',
        'patient_uid', v_uid,
        'attempt_history_logs_deleted', v_logs_deleted,
        'attempts_deleted', v_attempts_deleted,
        'progress_events_deleted', v_events_deleted,
        'focus_sound_deleted', v_focus_deleted,
        'notifications_deleted', v_notifications_deleted,
        'patient_requests_deleted', v_requests_deleted,
        'patients_deleted', v_patients_deleted,
        'appointments_deleted', v_appointments_deleted,
        'ratings_deleted', v_ratings_deleted,
        'profiles_deleted', v_profiles_deleted,
        'users_deleted', v_users_deleted
    );
END;
$$;

REVOKE ALL ON FUNCTION public.delete_patient_profile_atomic(TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.delete_patient_profile_atomic(TEXT) TO service_role;

COMMIT;
