-- ============================================================================
-- ROLLBACK SCRIPT FOR 002_atomic_reset_and_delete.sql
-- Non-destructive: drops only the two reset/delete RPC functions; does not
-- touch any tables, columns, or records.
-- ============================================================================

BEGIN;

DROP FUNCTION IF EXISTS public.reset_patient_progress_atomic(TEXT);
DROP FUNCTION IF EXISTS public.delete_patient_profile_atomic(TEXT);

COMMIT;
