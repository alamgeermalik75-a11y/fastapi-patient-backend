"""Login checks, system-only endpoints, and reset / delete that keep working
whatever order the SQL migrations and the code are deployed in."""
import pytest

from app.config import settings
from app.core.exceptions import AppException
from app.services.supabase_db_service import SupabaseDbService


@pytest.fixture
def production():
    original = settings.ENVIRONMENT
    settings.ENVIRONMENT = "production"
    yield
    settings.ENVIRONMENT = original


@pytest.mark.asyncio
async def test_junk_token_plus_someones_uid_is_rejected(client, production):
    res = await client.get(
        "/api/v1/attempts/history",
        headers={"Authorization": "Bearer not-a-real-token", "X-Patient-UID": "victim_uid"},
    )
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_uid_header_alone_is_rejected_in_production(client, production):
    res = await client.get("/api/v1/attempts/history", headers={"X-Patient-UID": "victim_uid"})
    assert res.status_code == 401


def test_production_is_the_default():
    from app.config import Settings

    assert Settings.model_fields["ENVIRONMENT"].default == "production"


@pytest.mark.asyncio
async def test_accept_reject_need_the_internal_key(client):
    original = settings.INTERNAL_API_KEY
    try:
        settings.INTERNAL_API_KEY = ""
        for action in ("accept", "reject"):
            res = await client.post(f"/api/v1/therapists/requests/abc/{action}")
            assert res.status_code == 403, action
        settings.INTERNAL_API_KEY = "k-123"
        res = await client.post(
            "/api/v1/therapists/requests/abc/accept", headers={"X-Internal-Key": "wrong"}
        )
        assert res.status_code == 403
        res = await client.post(
            "/api/v1/therapists/requests/abc/accept", headers={"X-Internal-Key": "k-123"}
        )
        assert res.status_code == 404  # allowed through; the request id doesn't exist
    finally:
        settings.INTERNAL_API_KEY = original


# ---- fake Supabase client -------------------------------------------------

class _Result:
    def __init__(self, data=None):
        self.data = data


class _Query:
    def __init__(self, sb, table):
        self.sb, self.table, self.op = sb, table, None

    def delete(self):
        self.op = "delete"
        return self

    def update(self, values):
        self.op = "update"
        return self

    def eq(self, *_):
        return self

    def execute(self):
        if self.table in self.sb.failing_tables:
            raise RuntimeError(f'relation "{self.table}" does not exist (42P01)')
        self.sb.calls.append(f"{self.op}:{self.table}")
        return _Result([])


class _Auth:
    def __init__(self, sb):
        self.admin = self
        self.sb = sb

    def delete_user(self, uid):
        self.sb.calls.append("auth_delete")


class FakeSupabase:
    def __init__(self, rpc_error=None, failing_tables=()):
        self.rpc_error = rpc_error
        self.failing_tables = set(failing_tables)
        self.calls = []
        self.auth = _Auth(self)

    def rpc(self, name, params):
        sb = self

        class _Rpc:
            def execute(self):
                sb.calls.append(f"rpc:{name}")
                if sb.rpc_error:
                    raise sb.rpc_error
                return _Result({"status": "success"})

        return _Rpc()

    def table(self, name):
        return _Query(self, name)


MISSING = RuntimeError(
    "{'code': 'PGRST202', 'message': 'Could not find the function "
    "public.reset_patient_progress_atomic(p_patient_uid) in the schema cache'}"
)


def _use(monkeypatch, sb):
    monkeypatch.setattr("app.services.supabase_db_service.get_supabase", lambda: sb)


def test_reset_works_before_the_sql_migrations(monkeypatch):
    sb = FakeSupabase(rpc_error=MISSING, failing_tables={"attempt_history_logs"})
    _use(monkeypatch, sb)
    res = SupabaseDbService.reset_progress("u1")
    assert res["status"] == "success"
    assert "delete:attempts" in sb.calls
    assert "delete:progress_events" in sb.calls
    assert "update:focus_sound" in sb.calls  # focus back to ب


def test_reset_with_migrations_uses_the_atomic_function(monkeypatch):
    sb = FakeSupabase()
    _use(monkeypatch, sb)
    SupabaseDbService.reset_progress("u1")
    assert sb.calls == ["rpc:reset_patient_progress_atomic"]


def test_reset_other_database_errors_are_still_reported(monkeypatch):
    sb = FakeSupabase(rpc_error=RuntimeError("connection reset by peer"))
    _use(monkeypatch, sb)
    with pytest.raises(AppException):
        SupabaseDbService.reset_progress("u1")
    assert "delete:attempts" not in sb.calls


def test_reset_fails_honestly_if_attempts_cannot_be_deleted(monkeypatch):
    sb = FakeSupabase(rpc_error=MISSING, failing_tables={"attempts"})
    _use(monkeypatch, sb)
    with pytest.raises(AppException):
        SupabaseDbService.reset_progress("u1")


def test_delete_profile_removes_data_before_the_login(monkeypatch):
    sb = FakeSupabase()
    _use(monkeypatch, sb)
    SupabaseDbService.delete_profile("u1")
    assert sb.calls == ["rpc:delete_patient_profile_atomic", "auth_delete"]


def test_delete_profile_failure_keeps_the_login(monkeypatch):
    sb = FakeSupabase(rpc_error=RuntimeError("timeout"))
    _use(monkeypatch, sb)
    with pytest.raises(AppException):
        SupabaseDbService.delete_profile("u1")
    assert "auth_delete" not in sb.calls


def test_delete_profile_works_before_the_sql_migrations(monkeypatch):
    sb = FakeSupabase(rpc_error=MISSING)
    _use(monkeypatch, sb)
    SupabaseDbService.delete_profile("u1")
    assert "delete:attempts" in sb.calls and "delete:profiles" in sb.calls
    assert sb.calls[-1] == "auth_delete"
