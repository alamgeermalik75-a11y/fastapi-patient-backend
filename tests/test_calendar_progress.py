import pytest
from datetime import datetime, timezone
from app.services.calendar_progress_helper import get_fixed_weeks_for_month


def test_fixed_week_boundaries_calendar_variants():
    # 28-day February -> 4 weeks only
    feb_2026 = get_fixed_weeks_for_month(2026, 2)
    assert len(feb_2026) == 4
    assert [(w["start_date"].day, w["end_date"].day) for w in feb_2026] == [
        (1, 7),
        (8, 14),
        (15, 21),
        (22, 28),
    ]

    # 29-day leap February -> 5 weeks (Week 5 has Feb 29 only)
    feb_2028 = get_fixed_weeks_for_month(2028, 2)
    assert len(feb_2028) == 5
    assert (feb_2028[4]["start_date"].day, feb_2028[4]["end_date"].day) == (29, 29)

    # 30-day November -> Week 5 has Nov 29-30
    nov_2026 = get_fixed_weeks_for_month(2026, 11)
    assert len(nov_2026) == 5
    assert (nov_2026[4]["start_date"].day, nov_2026[4]["end_date"].day) == (29, 30)

    # 31-day October -> Week 5 has Oct 29-31
    oct_2026 = get_fixed_weeks_for_month(2026, 10)
    assert len(oct_2026) == 5
    assert (oct_2026[4]["start_date"].day, oct_2026[4]["end_date"].day) == (29, 31)


@pytest.mark.asyncio
async def test_calendar_progress_monthly_weekly_and_no_double_count(client):
    headers = {"X-Patient-UID": "user_calendar_hist_1"}

    # Ensure profile exists
    await client.post(
        "/api/v1/profiles",
        json={"name": "Hist Child", "age": 7, "gender": "male"},
        headers=headers,
    )

    # Oct 3, 2026 (Week 1): failed attempt (50) + first-time pass (90)
    r1 = await client.post(
        "/api/v1/attempts",
        json={
            "item_id": "bay_initial_0",
            "alphabet_name": "bay",
            "level_key": "words",
            "score": 50,
            "client_timestamp": "2026-10-03T10:00:00Z",
            "tz_offset_minutes": 0,
            "idempotency_key": "k_oct3_1",
        },
        headers=headers,
    )
    assert r1.status_code == 201

    r2 = await client.post(
        "/api/v1/attempts",
        json={
            "item_id": "bay_initial_0",
            "alphabet_name": "bay",
            "level_key": "words",
            "score": 90,
            "client_timestamp": "2026-10-03T11:00:00Z",
            "tz_offset_minutes": 0,
            "idempotency_key": "k_oct3_2",
        },
        headers=headers,
    )
    assert r2.status_code == 201

    # Oct 10, 2026 (Week 2): new item pass (80)
    r3 = await client.post(
        "/api/v1/attempts",
        json={
            "item_id": "bay_initial_1",
            "alphabet_name": "bay",
            "level_key": "words",
            "score": 80,
            "client_timestamp": "2026-10-10T10:00:00Z",
            "tz_offset_minutes": 0,
            "idempotency_key": "k_oct10_1",
        },
        headers=headers,
    )
    assert r3.status_code == 201

    # Nov 10, 2026 (Nov Week 2): repeat ALREADY MASTERED item twice with equal/lower scores
    # AND send a duplicate retry with the exact same idempotency_key!
    for idx, sc in enumerate([75, 80], start=1):
        res = await client.post(
            "/api/v1/attempts",
            json={
                "item_id": "bay_initial_0",
                "alphabet_name": "bay",
                "level_key": "words",
                "score": sc,
                "client_timestamp": f"2026-11-10T1{idx}:00:00Z",
                "tz_offset_minutes": 0,
                "idempotency_key": f"k_nov10_{idx}",
            },
            headers=headers,
        )
        assert res.status_code == 201

    # Duplicate network retry must NOT double-count Practised or Passed
    dup_res = await client.post(
        "/api/v1/attempts",
        json={
            "item_id": "bay_initial_0",
            "alphabet_name": "bay",
            "level_key": "words",
            "score": 80,
            "client_timestamp": "2026-11-10T12:00:00Z",
            "tz_offset_minutes": 0,
            "idempotency_key": "k_nov10_2",
        },
        headers=headers,
    )
    assert dup_res.status_code == 201
    assert dup_res.json()["improved"] is False
    assert dup_res.json()["progress_earned"] == 0

    # Check October 2026 Monthly mode
    oct_month = await client.get(
        "/api/v1/attempts/calendar-progress?year=2026&month=10&mode=monthly",
        headers=headers,
    )
    assert oct_month.status_code == 200
    oct_data = oct_month.json()
    assert oct_data["mode"] == "monthly"
    assert len(oct_data["available_months"]) >= 12
    assert oct_data["period_start"] == "2026-10-01"
    assert oct_data["period_end"] == "2026-10-31"
    assert len(oct_data["bars"]) == 5
    assert oct_data["stats"]["practised"] == 3
    assert oct_data["stats"]["passed"] == 2
    assert oct_data["stats"]["avg_accuracy"] == pytest.approx((50 + 90 + 80) / 3, abs=0.1)
    assert oct_data["stats"]["course_gained"] > 0
    assert oct_data["bars"][0]["practised"] == 2
    assert oct_data["bars"][1]["practised"] == 1
    assert oct_data["bars"][4]["practised"] == 0

    # Check October 2026 Week 2 (Oct 8-14)
    oct_w2 = await client.get(
        "/api/v1/attempts/calendar-progress?year=2026&month=10&mode=weekly&week_number=2",
        headers=headers,
    )
    assert oct_w2.status_code == 200
    w2_data = oct_w2.json()
    assert w2_data["period_start"] == "2026-10-08"
    assert w2_data["period_end"] == "2026-10-14"
    assert len(w2_data["bars"]) == 7
    assert w2_data["stats"]["practised"] == 1
    assert w2_data["stats"]["passed"] == 1
    assert w2_data["stats"]["avg_accuracy"] == 80.0
    assert w2_data["stats"]["course_gained"] > 0
    # Oct 10 is index 2 (8, 9, 10)
    assert w2_data["bars"][2]["date"] == "2026-10-10"
    assert w2_data["bars"][2]["practised"] == 1

    # Check November 2026: previously mastered item repeated -> Practised=2, Passed=2, Avg=77.5, Course Gained=0.0
    nov_month = await client.get(
        "/api/v1/attempts/calendar-progress?year=2026&month=11&mode=monthly",
        headers=headers,
    )
    assert nov_month.status_code == 200
    nov_data = nov_month.json()
    assert nov_data["stats"]["practised"] == 2
    assert nov_data["stats"]["passed"] == 2
    assert nov_data["stats"]["avg_accuracy"] == 77.5
    assert nov_data["stats"]["course_gained"] == 0.0

    # Best score in attempts table remains 90 (not overwritten by 75 or 80)
    hist = await client.get("/api/v1/attempts/history?alphabet_name=bay&level_key=words", headers=headers)
    assert hist.status_code == 200
    by_item = {row["item_id"]: row["score"] for row in hist.json()}
    assert by_item["bay_initial_0"] == 90

    # Existing /attempts/overview regression check
    overview = await client.get("/api/v1/attempts/overview", headers=headers)
    assert overview.status_code == 200
    assert overview.json()["overall_progress"] > 0
