"""Practice streak: a running count of consecutive practice days (not a
7-day yes/no badge), best streak, this week, and milestones that stay earned."""
from datetime import date, timedelta

import pytest

from app.services.streak_helper import compute_streak

TODAY = date(2026, 12, 5)  # a Saturday


def days_back(*offsets):
    return [TODAY - timedelta(days=o) for o in offsets]


def test_no_practice():
    s = compute_streak([], TODAY)
    assert s["current_streak_days"] == 0
    assert s["best_streak_days"] == 0
    assert s["practised_today"] is False
    assert s["next_milestone_days"] == 3
    assert not any(m["earned"] for m in s["milestones"])


def test_counts_past_seven_days():
    s = compute_streak(days_back(*range(10)), TODAY)  # 10 days in a row up to today
    assert s["current_streak_days"] == 10
    assert s["best_streak_days"] == 10
    assert s["next_milestone_days"] == 14
    earned = {m["days"]: m["earned"] for m in s["milestones"]}
    assert earned[3] and earned[7] and not earned[14]


def test_not_yet_practised_today_keeps_the_streak():
    s = compute_streak(days_back(1, 2, 3), TODAY)
    assert s["current_streak_days"] == 3
    assert s["practised_today"] is False


def test_missed_day_breaks_streak_but_best_and_badges_stay():
    # 8 days in a row ending 3 days ago, then a gap, then today.
    s = compute_streak(days_back(0, *range(3, 11)), TODAY)
    assert s["current_streak_days"] == 1
    assert s["best_streak_days"] == 8
    earned = {m["days"]: m["earned"] for m in s["milestones"]}
    assert earned[7] is True, "a badge once earned is never taken back"
    assert s["next_milestone_days"] == 3


def test_two_days_missed_resets_current_to_zero():
    s = compute_streak(days_back(2, 3, 4), TODAY)
    assert s["current_streak_days"] == 0
    assert s["best_streak_days"] == 3


def test_this_week_runs_monday_to_sunday():
    s = compute_streak(days_back(0, 1, 3), TODAY)  # Sat, Fri, Wed
    week = s["week"]
    assert [w["label"] for w in week] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert week[0]["date"] == "2026-11-30"
    assert [w["practised"] for w in week] == [False, False, True, False, True, True, False]
    assert week[5]["is_today"] and week[6]["is_future"]
    assert s["days_practised_this_week"] == 3


def test_future_dates_are_ignored():
    s = compute_streak([TODAY + timedelta(days=1), TODAY], TODAY)
    assert s["current_streak_days"] == 1


@pytest.mark.asyncio
async def test_streak_endpoint(client):
    headers = {"X-Patient-UID": "streak_child"}
    res = await client.get("/api/v1/attempts/streak?tz_offset_minutes=300", headers=headers)
    assert res.status_code == 200
    assert res.json()["current_streak_days"] == 0

    res = await client.post(
        "/api/v1/attempts",
        json={"item_id": "bay_words_0", "alphabet_name": "bay", "level_key": "words",
              "score": 80, "tz_offset_minutes": 300},
        headers=headers,
    )
    assert res.status_code == 201
    res = await client.get("/api/v1/attempts/streak?tz_offset_minutes=300", headers=headers)
    body = res.json()
    assert body["current_streak_days"] == 1
    assert body["practised_today"] is True
    assert body["days_practised_this_week"] == 1


@pytest.mark.asyncio
async def test_streak_needs_login(client):
    from app.config import settings

    original = settings.ENVIRONMENT
    settings.ENVIRONMENT = "production"
    try:
        res = await client.get("/api/v1/attempts/streak")
        assert res.status_code == 401
    finally:
        settings.ENVIRONMENT = original


@pytest.mark.asyncio
async def test_each_child_has_their_own_streak(client):
    a = {"X-Patient-UID": "child_a"}
    b = {"X-Patient-UID": "child_b"}
    res = await client.post(
        "/api/v1/attempts",
        json={"item_id": "bay_words_1", "alphabet_name": "bay", "level_key": "words",
              "score": 90, "tz_offset_minutes": 300},
        headers=a,
    )
    assert res.status_code == 201
    sa = (await client.get("/api/v1/attempts/streak?tz_offset_minutes=300", headers=a)).json()
    sb = (await client.get("/api/v1/attempts/streak?tz_offset_minutes=300", headers=b)).json()
    assert sa["current_streak_days"] == 1
    assert sb["current_streak_days"] == 0, "child B must not see child A's practice"
    assert sb["days_practised_this_week"] == 0


def test_supabase_streak_reads_this_childs_recent_days(monkeypatch):
    from datetime import datetime, timezone
    from app.services.supabase_db_service import SupabaseDbService

    today = datetime.now(timezone.utc).date()
    seen = {}

    class Q:
        def __init__(self, table):
            self.table = table

        def select(self, cols):
            seen["select"] = cols
            return self

        def eq(self, col, val):
            seen["eq"] = (col, val)
            return self

        def gte(self, col, val):
            seen["gte"] = (col, val)
            return self

        def order(self, *a, **k):
            return self

        def range(self, *a):
            return self

        def execute(self):
            class R:
                data = [{"effective_local_date": (today - timedelta(days=i)).isoformat()} for i in range(3)]
            return R()

    class SB:
        def table(self, name):
            seen["table"] = name
            return Q(name)

    monkeypatch.setattr("app.services.supabase_db_service.get_supabase", lambda: SB())
    out = SupabaseDbService.get_practice_streak("child_x", tz_offset_minutes=0)
    assert seen["table"] == "attempt_history_logs"
    assert seen["eq"] == ("patient_uid", "child_x")
    assert seen["gte"][0] == "effective_local_date"
    assert out["current_streak_days"] == 3
