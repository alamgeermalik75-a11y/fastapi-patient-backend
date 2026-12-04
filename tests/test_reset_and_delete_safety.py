import jwt
import pytest
from datetime import date, datetime, time, timedelta, timezone
from unittest.mock import MagicMock, patch
from sqlalchemy import select, func

from app.config import settings
from app.core.exceptions import AppException, BadRequestException
from app.models.appointment import Appointment
from app.models.attempt import Attempt, AttemptHistoryLog, ProgressEvent
from app.models.notification import Notification
from app.models.profile import FocusSound, Profile
from app.models.rating import Rating
from app.models.therapist import Patient, PatientRequest
from app.services.supabase_db_service import SupabaseDbService


def _bearer_headers(uid: str) -> dict:
    now = datetime.now(timezone.utc)
    tok = jwt.encode(
        {
            "sub": uid,
            "token_type": "access",
            "iat": now,
            "exp": now + timedelta(minutes=15),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {tok}"}


async def _seed_patient_full_data(
    client, db_session, uid: str, sound: str = "ت", alpha: str = "tay", appt_hour: int = 10
):
    headers = {"X-Patient-UID": uid}
    prof_res = await client.post(
        "/api/v1/profiles",
        json={
            "parent_name": f"Parent {uid}",
            "child_name": f"Child {uid}",
            "phone": "+923001234567",
            "sound": sound,
            "alphabet_name": alpha,
            "age": 7,
        },
        headers=headers,
    )
    assert prof_res.status_code in (200, 201)

    att_res = await client.post(
        "/api/v1/attempts",
        json={
            "item_id": "bay_initial_0",
            "alphabet_name": "bay",
            "level_key": "words",
            "score": 88,
            "idempotency_key": f"seed_{uid}_1",
        },
        headers=headers,
    )
    assert att_res.status_code == 201

    # Add clinical link, pending request, appointment, rating, extra notification
    db_session.add(
        Patient(
            doctor_id="doc-1234-uuid",
            patient_uid=uid,
            name=f"Child {uid}",
            age=7,
            phone="03001234567",
            parent_email=f"{uid}@example.com",
        )
    )
    db_session.add(
        PatientRequest(
            doctor_id="doc-1234-uuid",
            patient_uid=uid,
            patient_name=f"Child {uid}",
            age=7,
            status="accepted",
        )
    )
    db_session.add(
        Appointment(
            doctor_id="doc-1234-uuid",
            patient_uid=uid,
            patient_name=f"Child {uid}",
            appointment_date=date(2026, 12, 10),
            start_time=time(appt_hour, 0),
            end_time=time(appt_hour, 30),
            status="confirmed",
        )
    )
    db_session.add(
        Rating(
            doctor_id="doc-1234-uuid",
            patient_uid=uid,
            rating=5,
        )
    )
    db_session.add(
        Notification(
            patient_uid=uid,
            icon="📅",
            message=f"Seeded notification for {uid}",
            is_read=False,
        )
    )
    await db_session.commit()


async def _count_for_uid(db_session, model, uid: str) -> int:
    res = await db_session.execute(
        select(func.count()).select_from(model).where(model.patient_uid == uid)
    )
    return int(res.scalar() or 0)


@pytest.mark.asyncio
async def test_reset_progress_deletes_all_progress_and_preserves_other_data(client, db_session):
    uid_a = "patient-reset-a"
    uid_b = "patient-reset-b"
    await _seed_patient_full_data(client, db_session, uid_a, sound="ت", alpha="tay", appt_hour=10)
    await _seed_patient_full_data(client, db_session, uid_b, sound="پ", alpha="pay", appt_hour=11)

    res = await client.delete("/api/v1/attempts/reset", headers=_bearer_headers(uid_a))
    assert res.status_code == 200
    assert res.json() == {
        "status": "success",
        "message": "All progress and attempts reset to zero successfully.",
    }

    # Patient A progress records & attempt_history_logs wiped; focus_sound reset to bay
    assert await _count_for_uid(db_session, AttemptHistoryLog, uid_a) == 0
    assert await _count_for_uid(db_session, Attempt, uid_a) == 0
    assert await _count_for_uid(db_session, ProgressEvent, uid_a) == 0
    focus_a = (
        await db_session.execute(select(FocusSound).where(FocusSound.patient_uid == uid_a))
    ).scalar_one()
    assert focus_a.alphabet_name == "bay"
    assert focus_a.sound == "ب"
    assert focus_a.progress == 0.0

    # Patient A non-progress records remain intact
    assert await _count_for_uid(db_session, Profile, uid_a) == 1
    assert await _count_for_uid(db_session, Notification, uid_a) >= 1
    assert await _count_for_uid(db_session, Appointment, uid_a) == 1
    assert await _count_for_uid(db_session, Patient, uid_a) == 1

    # Patient B completely untouched
    assert await _count_for_uid(db_session, AttemptHistoryLog, uid_b) == 1
    assert await _count_for_uid(db_session, Attempt, uid_b) == 1
    assert await _count_for_uid(db_session, ProgressEvent, uid_b) == 1
    focus_b = (
        await db_session.execute(select(FocusSound).where(FocusSound.patient_uid == uid_b))
    ).scalar_one()
    assert focus_b.alphabet_name == "pay"


@pytest.mark.asyncio
async def test_reset_progress_failure_rolls_back_all_deletions(client, db_session):
    uid = "patient-reset-rollback"
    await _seed_patient_full_data(client, db_session, uid, sound="ت", alpha="tay")

    # Simulate failure when committing after deleting AttemptHistoryLog/Attempt/ProgressEvent
    with patch.object(db_session, "commit", side_effect=RuntimeError("Simulated DB commit failure")):
        res = await client.delete("/api/v1/attempts/reset", headers=_bearer_headers(uid))
        assert res.status_code == 500
        assert res.json().get("status") != "success"

    # Rollback must have restored all deleted rows!
    assert await _count_for_uid(db_session, AttemptHistoryLog, uid) == 1
    assert await _count_for_uid(db_session, Attempt, uid) == 1
    assert await _count_for_uid(db_session, ProgressEvent, uid) == 1
    focus = (
        await db_session.execute(select(FocusSound).where(FocusSound.patient_uid == uid))
    ).scalar_one()
    assert focus.alphabet_name == "tay"


@pytest.mark.asyncio
async def test_delete_profile_removes_all_patient_records_and_preserves_other_patient(client, db_session):
    uid_a = "patient-delete-a"
    uid_b = "patient-delete-b"
    await _seed_patient_full_data(client, db_session, uid_a, appt_hour=12)
    await _seed_patient_full_data(client, db_session, uid_b, appt_hour=13)

    del_res = await client.delete("/api/v1/profiles/me", headers=_bearer_headers(uid_a))
    assert del_res.status_code == 204

    for model in [
        AttemptHistoryLog,
        Attempt,
        ProgressEvent,
        FocusSound,
        Notification,
        PatientRequest,
        Patient,
        Appointment,
        Rating,
        Profile,
    ]:
        assert await _count_for_uid(db_session, model, uid_a) == 0, f"{model.__tablename__} not cleaned for {uid_a}"
        assert await _count_for_uid(db_session, model, uid_b) == 1 or (
            model is Notification and await _count_for_uid(db_session, model, uid_b) >= 1
        ), f"{model.__tablename__} for {uid_b} was affected!"


@pytest.mark.asyncio
async def test_delete_profile_failure_rolls_back_and_does_not_return_204(client, db_session):
    uid = "patient-delete-rollback"
    await _seed_patient_full_data(client, db_session, uid)

    with patch.object(db_session, "commit", side_effect=RuntimeError("Simulated profile delete failure")):
        del_res = await client.delete("/api/v1/profiles/me", headers=_bearer_headers(uid))
        assert del_res.status_code == 500

    # All records across all tables (including attempt_history_logs) must remain intact
    for model in [
        AttemptHistoryLog,
        Attempt,
        ProgressEvent,
        FocusSound,
        Notification,
        PatientRequest,
        Patient,
        Appointment,
        Rating,
        Profile,
    ]:
        assert await _count_for_uid(db_session, model, uid) >= 1, f"{model.__tablename__} was partially deleted!"


@pytest.mark.asyncio
async def test_reset_and_delete_require_valid_auth_and_reject_mismatched_headers(client):
    r_unauth_reset = await client.delete("/api/v1/attempts/reset")
    assert r_unauth_reset.status_code == 401

    r_unauth_del = await client.delete("/api/v1/profiles/me")
    assert r_unauth_del.status_code == 401

    r_mismatch_reset = await client.delete(
        "/api/v1/attempts/reset",
        headers={**_bearer_headers("real-uid"), "X-Patient-UID": "victim-uid"},
    )
    assert r_mismatch_reset.status_code == 403

    r_mismatch_del = await client.delete(
        "/api/v1/profiles/me",
        headers={**_bearer_headers("real-uid"), "X-Patient-UID": "victim-uid"},
    )
    assert r_mismatch_del.status_code == 403


def test_supabase_reset_progress_uses_atomic_rpc_and_fails_loudly():
    mock_sb = MagicMock()
    mock_sb.rpc.return_value.execute.return_value = MagicMock(data={"status": "success"})

    with patch("app.services.supabase_db_service.get_supabase", return_value=mock_sb):
        res = SupabaseDbService.reset_progress("patient-123")
        assert res["status"] == "success"
        mock_sb.rpc.assert_called_once_with(
            "reset_patient_progress_atomic", {"p_patient_uid": "patient-123"}
        )
        # Ensure sequential non-atomic table deletes were NOT invoked
        mock_sb.table.assert_not_called()

    # Empty UID rejected
    with pytest.raises(BadRequestException):
        SupabaseDbService.reset_progress("   ")

    # RPC exception must NOT be swallowed or return success
    mock_sb_fail = MagicMock()
    mock_sb_fail.rpc.return_value.execute.side_effect = RuntimeError("RPC error")
    with patch("app.services.supabase_db_service.get_supabase", return_value=mock_sb_fail):
        with pytest.raises(AppException) as exc_info:
            SupabaseDbService.reset_progress("patient-123")
        assert exc_info.value.status_code == 500
        mock_sb_fail.table.assert_not_called()


def test_supabase_delete_profile_uses_atomic_rpc_and_propagates_errors():
    # 1. Success when auth user does not exist (404 / user not found) + atomic RPC succeeds
    mock_sb = MagicMock()
    mock_sb.auth.admin.delete_user.side_effect = Exception("User not found (404)")
    mock_sb.rpc.return_value.execute.return_value = MagicMock(data={"status": "success"})
    with patch("app.services.supabase_db_service.get_supabase", return_value=mock_sb):
        SupabaseDbService.delete_profile("patient-abc")
        mock_sb.auth.admin.delete_user.assert_called_once_with("patient-abc")
        mock_sb.rpc.assert_called_once_with(
            "delete_patient_profile_atomic", {"p_patient_uid": "patient-abc"}
        )
        mock_sb.table.assert_not_called()

    # 2. Data is deleted first; an Auth Admin error afterwards is only logged
    # (deleting the login first left data without a login when the RPC failed).
    mock_sb_auth_err = MagicMock()
    mock_sb_auth_err.auth.admin.delete_user.side_effect = RuntimeError("Auth service timeout")
    mock_sb_auth_err.rpc.return_value.execute.return_value = MagicMock(data={"status": "success"})
    with patch("app.services.supabase_db_service.get_supabase", return_value=mock_sb_auth_err):
        SupabaseDbService.delete_profile("patient-abc")
        mock_sb_auth_err.rpc.assert_called_once()
        mock_sb_auth_err.auth.admin.delete_user.assert_called_once_with("patient-abc")

    # 3. RPC failure raises 500 instead of silently returning None (204)
    mock_sb_rpc_err = MagicMock()
    mock_sb_rpc_err.rpc.return_value.execute.side_effect = RuntimeError("DB deadlock")
    with patch("app.services.supabase_db_service.get_supabase", return_value=mock_sb_rpc_err):
        with pytest.raises(AppException) as exc_info:
            SupabaseDbService.delete_profile("patient-abc")
        assert exc_info.value.status_code == 500
        mock_sb_rpc_err.table.assert_not_called()
        mock_sb_rpc_err.auth.admin.delete_user.assert_not_called()  # login kept

    # 4. Empty UID rejected
    with pytest.raises(BadRequestException):
        SupabaseDbService.delete_profile("")
