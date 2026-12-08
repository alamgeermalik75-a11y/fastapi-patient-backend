-- 003: booking and therapist-link fixes
-- Run once in Supabase (SQL Editor). Safe to run again.
-- The apps already work before this is run; this adds the database-level
-- protection and the "who cancelled" column.

begin;

-- 1) Who cancelled an appointment: 'parent', 'therapist' or 'unlink'.
--    The parent's "too many cancellations" limit counts only 'parent'.
alter table public.appointments
  add column if not exists cancelled_by text;

-- 2) patient_requests status values used by both backends.
--    Drops the old status check and the old UNIQUE(doctor_id, patient_uid, status),
--    which made a second decline/unlink for the same parent and therapist fail.
do $$
declare
  c record;
begin
  for c in
    select con.conname
    from pg_constraint con
    join pg_class rel on rel.oid = con.conrelid
    join pg_namespace nsp on nsp.oid = rel.relnamespace
    where nsp.nspname = 'public'
      and rel.relname = 'patient_requests'
      and (
        (con.contype = 'c' and pg_get_constraintdef(con.oid) ilike '%status%')
        or (con.contype = 'u' and pg_get_constraintdef(con.oid) ilike '%status%')
      )
  loop
    execute format('alter table public.patient_requests drop constraint %I', c.conname);
  end loop;
end $$;

alter table public.patient_requests
  add constraint check_patient_request_status
  check (status in ('pending', 'accepted', 'declined', 'rejected', 'cancelled'));

-- Only one OPEN request per parent and therapist; history rows may repeat.
create unique index if not exists uq_patient_requests_pending
  on public.patient_requests (doctor_id, patient_uid)
  where status = 'pending';

commit;

-- 3) No double booking: one active appointment per therapist, date and start time.
--    Cancelled sessions free the slot again.
--    If this fails with "could not create unique index", there are already
--    double bookings. See them with:
--      select doctor_id, appointment_date, start_time, count(*)
--      from public.appointments
--      where status in ('pending', 'confirmed', 'booked')
--      group by 1, 2, 3 having count(*) > 1;
--    cancel the extra ones, then run this statement again.
create unique index if not exists uq_active_therapist_booking
  on public.appointments (doctor_id, appointment_date, start_time)
  where status in ('pending', 'confirmed', 'booked');
