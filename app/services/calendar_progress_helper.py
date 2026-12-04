import calendar
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo


PASSING_SCORE_THRESHOLD = 70


def resolve_user_tz(
    tz_offset_minutes: Optional[int] = 0,
    iana_timezone: Optional[str] = None,
) -> timezone | ZoneInfo:
    """Resolve user timezone preferring valid IANA zone, falling back to fixed offset."""
    if iana_timezone:
        cleaned = iana_timezone.strip()
        if cleaned:
            try:
                return ZoneInfo(cleaned)
            except Exception:
                pass
    offset = max(-720, min(840, int(tz_offset_minutes or 0)))
    return timezone(timedelta(minutes=offset))


def parse_utc_datetime(raw: Any) -> Optional[datetime]:
    """Parse ISO string or datetime object into timezone-aware UTC datetime."""
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return None
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
        except Exception:
            return None
    return None


def parse_local_date(
    raw_date: Any,
    fallback_ts: Any = None,
    tz_offset_minutes: Optional[int] = 0,
    iana_timezone: Optional[str] = None,
) -> Optional[date]:
    """Parse stored YYYY-MM-DD local date, or derive from timestamp + timezone."""
    if isinstance(raw_date, date) and not isinstance(raw_date, datetime):
        return raw_date
    if isinstance(raw_date, datetime):
        return raw_date.date()
    if isinstance(raw_date, str):
        s = raw_date.strip()
        if s:
            try:
                return date.fromisoformat(s[:10])
            except Exception:
                pass
    dt = parse_utc_datetime(fallback_ts)
    if dt is None:
        return None
    return dt.astimezone(resolve_user_tz(tz_offset_minutes, iana_timezone)).date()


def compute_effective_local_date(
    event_ts: Optional[datetime],
    tz_offset_minutes: Optional[int] = 0,
    iana_timezone: Optional[str] = None,
) -> date:
    """Compute effective calendar date in user's local timezone."""
    dt = event_ts or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(resolve_user_tz(tz_offset_minutes, iana_timezone)).date()


def get_fixed_weeks_for_month(year: int, month: int) -> List[Dict[str, Any]]:
    """
    Divide a month strictly into fixed calendar blocks:
      Week 1: 1-7
      Week 2: 8-14
      Week 3: 15-21
      Week 4: 22-28
      Week 5: 29-last_day (omitted when month has 28 days)
    """
    _, last_day = calendar.monthrange(year, month)
    month_abbr = calendar.month_abbr[month]
    ranges: List[Tuple[int, int]] = [
        (1, 7),
        (8, 14),
        (15, 21),
        (22, 28),
    ]
    if last_day >= 29:
        ranges.append((29, last_day))

    weeks: List[Dict[str, Any]] = []
    for idx, (s_day, e_day) in enumerate(ranges, start=1):
        range_lbl = f"{month_abbr} {s_day}" if s_day == e_day else f"{month_abbr} {s_day}\u2013{e_day}"
        weeks.append({
            "week_number": idx,
            "label": f"Week {idx}",
            "range_label": range_lbl,
            "start_date": date(year, month, s_day),
            "end_date": date(year, month, e_day),
        })
    return weeks


def compute_period_course_gained(
    start_date: date,
    end_date: date,
    first_time_passes: List[Dict[str, Any]],
) -> float:
    """
    Compute Course Gained (%) strictly within [start_date, end_date] from
    first-time-pass events. Averaged per sound practiced, never double-counted.
    """
    period_passes = [p for p in first_time_passes if start_date <= p["date"] <= end_date]
    if not period_passes:
        return 0.0

    sound_gains: Dict[str, float] = {}
    for p in period_passes:
        s_name = p["alphabet_name"]
        sound_gains[s_name] = sound_gains.get(s_name, 0.0) + p["contribution"]

    if not sound_gains:
        return 0.0

    avg_gain = sum(sound_gains.values()) / len(sound_gains)
    return round(avg_gain, 2)


def _compute_log_metrics(
    period_logs: List[Dict[str, Any]],
    start_date: date,
    end_date: date,
    first_time_passes: List[Dict[str, Any]],
) -> Dict[str, Any]:
    practised = len(period_logs)
    if practised == 0:
        avg_acc = 0.0
        passed = 0
    else:
        scores = [int(item.get("score") or 0) for item in period_logs]
        avg_acc = round(sum(scores) / practised, 1)
        passed = sum(1 for sc in scores if sc >= PASSING_SCORE_THRESHOLD)

    course_gained = compute_period_course_gained(start_date, end_date, first_time_passes)
    return {
        "practised": practised,
        "avg_accuracy": avg_acc,
        "passed": passed,
        "course_gained": course_gained,
    }


def build_calendar_progress_payload(
    logs: List[Dict[str, Any]],
    first_time_passes: List[Dict[str, Any]],
    year: Optional[int],
    month: Optional[int],
    mode: str,
    week_number: Optional[int],
    today_local_date: date,
) -> Dict[str, Any]:
    """Build complete period-specific Monthly/Weekly historical progress response."""
    sel_year = year or today_local_date.year
    sel_month = month or today_local_date.month
    norm_mode = "weekly" if (mode or "").strip().lower() == "weekly" else "monthly"

    # Always include trailing 12 months so previous months (e.g., Nov/Oct)
    # are selectable even before any attempts exist in those months.
    month_set = {
        (today_local_date.year, today_local_date.month),
        (sel_year, sel_month),
    }
    y_cursor, m_cursor = today_local_date.year, today_local_date.month
    for _ in range(12):
        month_set.add((y_cursor, m_cursor))
        m_cursor -= 1
        if m_cursor == 0:
            m_cursor = 12
            y_cursor -= 1
    for row in logs:
        d = row.get("date")
        if isinstance(d, date):
            month_set.add((d.year, d.month))
    for p in first_time_passes:
        d = p.get("date")
        if isinstance(d, date):
            month_set.add((d.year, d.month))

    available_months = [
        {
            "year": y,
            "month": m,
            "label": f"{calendar.month_name[m]} {y}",
        }
        for (y, m) in sorted(month_set, reverse=True)
    ]

    weeks = get_fixed_weeks_for_month(sel_year, sel_month)
    available_weeks = [
        {
            "week_number": w["week_number"],
            "label": w["label"],
            "range_label": w["range_label"],
            "start_date": w["start_date"].isoformat(),
            "end_date": w["end_date"].isoformat(),
        }
        for w in weeks
    ]

    month_name = calendar.month_name[sel_month]
    month_abbr = calendar.month_abbr[sel_month]
    _, last_day = calendar.monthrange(sel_year, sel_month)
    has_any_history = bool(logs or first_time_passes)

    if norm_mode == "monthly":
        period_start = date(sel_year, sel_month, 1)
        period_end = date(sel_year, sel_month, last_day)
        period_label = f"{month_name} {sel_year}"
        selected_week = None

        bars: List[Dict[str, Any]] = []
        for w in weeks:
            w_start: date = w["start_date"]
            w_end: date = w["end_date"]
            w_logs = [r for r in logs if w_start <= r["date"] <= w_end]
            m = _compute_log_metrics(w_logs, w_start, w_end, first_time_passes)
            bars.append({
                "label": f"Wk {w['week_number']}",
                "range_label": w["range_label"],
                "start_date": w_start.isoformat(),
                "end_date": w_end.isoformat(),
                "date": None,
                "week_number": w["week_number"],
                "practised": m["practised"],
                "avg_accuracy": m["avg_accuracy"],
                "passed": m["passed"],
                "course_gained": m["course_gained"],
                "progress": m["course_gained"],
            })
    else:
        if week_number is None:
            if sel_year == today_local_date.year and sel_month == today_local_date.month:
                default_wk = ((today_local_date.day - 1) // 7) + 1
            else:
                default_wk = 1
            selected_week = min(len(weeks), max(1, default_wk))
        else:
            selected_week = min(len(weeks), max(1, int(week_number)))

        chosen = weeks[selected_week - 1]
        period_start = chosen["start_date"]
        period_end = chosen["end_date"]
        period_label = f"{chosen['label']} \u2022 {chosen['range_label']}, {sel_year}"

        bars = []
        day_cursor = period_start
        while day_cursor <= period_end:
            d_logs = [r for r in logs if r["date"] == day_cursor]
            m = _compute_log_metrics(d_logs, day_cursor, day_cursor, first_time_passes)
            bars.append({
                "label": f"{day_cursor.day}/{day_cursor.month}",
                "range_label": f"{month_abbr} {day_cursor.day}",
                "start_date": day_cursor.isoformat(),
                "end_date": day_cursor.isoformat(),
                "date": day_cursor.isoformat(),
                "week_number": selected_week,
                "practised": m["practised"],
                "avg_accuracy": m["avg_accuracy"],
                "passed": m["passed"],
                "course_gained": m["course_gained"],
                "progress": m["course_gained"],
            })
            day_cursor += timedelta(days=1)

    period_logs = [r for r in logs if period_start <= r["date"] <= period_end]
    stats = _compute_log_metrics(period_logs, period_start, period_end, first_time_passes)

    return {
        "year": sel_year,
        "month": sel_month,
        "month_label": f"{month_name} {sel_year}",
        "mode": norm_mode,
        "week_number": selected_week,
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "period_label": period_label,
        "has_any_history": has_any_history,
        "available_months": available_months,
        "available_weeks": available_weeks,
        "stats": stats,
        "bars": bars,
    }
