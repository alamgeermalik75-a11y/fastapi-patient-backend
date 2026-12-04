"""Practice streak: consecutive local days with at least one practice attempt.

Built from the days the child practised (attempt_history_logs keeps every
attempt with its local date). Nothing extra is stored: the current streak,
best streak, this week's days and the earned milestones are worked out from
those days each time.
"""
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List

# Badges. Once the best streak reaches one it stays earned, even if the
# current streak later breaks.
STREAK_MILESTONES = [3, 7, 14, 30, 50, 100]

_WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _run_ending_on(days: set, last: date) -> int:
    count = 0
    d = last
    while d in days:
        count += 1
        d -= timedelta(days=1)
    return count


def compute_streak(practice_days: Iterable[date], today: date) -> Dict[str, Any]:
    days = {d for d in practice_days if isinstance(d, date) and d <= today}

    practised_today = today in days
    yesterday = today - timedelta(days=1)
    # A streak is still alive until the end of today: practising yesterday
    # but not yet today keeps it (the child can still practise today).
    if practised_today:
        current = _run_ending_on(days, today)
    elif yesterday in days:
        current = _run_ending_on(days, yesterday)
    else:
        current = 0

    best = 0
    for d in days:
        if d - timedelta(days=1) not in days:  # start of a run
            best = max(best, _run_ending_on(days, _last_of_run(days, d)))
    best = max(best, current)

    week_start = today - timedelta(days=today.weekday())  # Monday
    week: List[Dict[str, Any]] = []
    for i in range(7):
        d = week_start + timedelta(days=i)
        week.append({
            "date": d.isoformat(),
            "label": _WEEKDAY_LABELS[i],
            "practised": d in days,
            "is_today": d == today,
            "is_future": d > today,
        })

    next_milestone = next((m for m in STREAK_MILESTONES if m > current), None)
    return {
        "current_streak_days": current,
        "best_streak_days": best,
        "practised_today": practised_today,
        "days_practised_this_week": sum(1 for w in week if w["practised"]),
        "week": week,
        "milestones": [
            {"days": m, "earned": best >= m} for m in STREAK_MILESTONES
        ],
        "next_milestone_days": next_milestone,
        "today": today.isoformat(),
    }


def _last_of_run(days: set, start: date) -> date:
    d = start
    while d + timedelta(days=1) in days:
        d += timedelta(days=1)
    return d
