-- ============================================================================
-- NON-DESTRUCTIVE ROLLBACK SCRIPT FOR PHASE 2 MIGRATION
-- Safe behavior:
--   * Disables the atomic RPC so backend falls back cleanly to original writes.
--   * PRESERVES public.attempt_history_logs and all collected historical rows.
--   * Does NOT touch public.attempts or public.progress_events.
-- ============================================================================

BEGIN;

DROP FUNCTION IF EXISTS public.record_attempt_atomic(
    TEXT, TEXT, TEXT, TEXT, INTEGER, TIMESTAMPTZ, INTEGER, TEXT, DATE, TEXT
);

COMMIT;
