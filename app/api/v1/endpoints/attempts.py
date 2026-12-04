from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import get_current_user_uid
from app.schemas.attempt import (
    CreateAttemptRequest,
    AttemptResultResponse,
    AttemptResponse,
    ProgressOverviewResponse,
    CalendarProgressResponse,
)
from app.services.progress_service import ProgressService
from app.config import settings
from app.services.supabase_db_service import SupabaseDbService

router = APIRouter(prefix="/attempts", tags=["Practice Attempts"])

@router.post("", response_model=AttemptResultResponse, status_code=status.HTTP_201_CREATED)
async def record_practice_attempt(
    data: CreateAttemptRequest,
    current_uid: str = Depends(get_current_user_uid),
    db: AsyncSession = Depends(get_db)
):
    """
    Log a pronunciation attempt with atomic unique-item highest-score logic,
    category 20% calculation, sequential gating, and overall progress.
    """
    if settings.SUPABASE_SERVICE_ROLE_KEY:
        res = SupabaseDbService.record_attempt(
            current_uid,
            data.item_id,
            data.alphabet_name,
            data.level_key,
            data.score,
            client_timestamp=data.client_timestamp,
            tz_offset_minutes=data.tz_offset_minutes,
            iana_timezone=data.iana_timezone,
            idempotency_key=data.idempotency_key,
        )
        return AttemptResultResponse(
            attempt=AttemptResponse.model_validate(res["attempt"]),
            milestone_notification=res.get("milestone_notification"),
            sound_mastered=res.get("sound_mastered", False),
            next_sound=res.get("next_sound"),
            focus_progress=res.get("focus_progress", 0.0),
            category_progress=res.get("category_progress"),
            alphabet_progress=res.get("alphabet_progress"),
            overall_progress=res.get("overall_progress"),
            improved=res.get("improved"),
            progress_earned=res.get("progress_earned"),
            is_category_completed=res.get("is_category_completed"),
            next_category_unlocked=res.get("next_category_unlocked"),
        )

    return await ProgressService.record_attempt(db, current_uid, data)

@router.get("/overview", response_model=ProgressOverviewResponse)
@router.get("/progress", response_model=ProgressOverviewResponse)
async def get_progress_overview(
    alphabet_name: Optional[str] = Query(None),
    tz_offset_minutes: Optional[int] = Query(0),
    current_uid: str = Depends(get_current_user_uid),
    db: AsyncSession = Depends(get_db)
):
    """
    Fetch authenticated patient's progress overview:
    - overall progress across all 36 alphabets
    - current alphabet progress
    - 5 categories breakdown with percentage, unlock and completion states
    - daily, weekly, and monthly progress
    """
    if settings.SUPABASE_SERVICE_ROLE_KEY:
        data = SupabaseDbService.get_progress_overview(current_uid, alphabet_name, tz_offset_minutes=tz_offset_minutes or 0)
        return ProgressOverviewResponse.model_validate(data)

    return await ProgressService.get_progress_overview(db, current_uid, alphabet_name, tz_offset_minutes=tz_offset_minutes or 0)


@router.get("/calendar-progress", response_model=CalendarProgressResponse)
async def get_calendar_progress(
    year: Optional[int] = Query(None, ge=2020, le=2100),
    month: Optional[int] = Query(None, ge=1, le=12),
    mode: str = Query("monthly", pattern=r"^(monthly|weekly)$"),
    week_number: Optional[int] = Query(None, ge=1, le=5),
    tz_offset_minutes: int = Query(0, ge=-720, le=840),
    iana_timezone: Optional[str] = Query(None, max_length=100),
    current_uid: str = Depends(get_current_user_uid),
    db: AsyncSession = Depends(get_db),
):
    """
    Fetch period-specific Monthly or Weekly historical progress using fixed calendar blocks:
    Week 1 (1-7), Week 2 (8-14), Week 3 (15-21), Week 4 (22-28), Week 5 (29-last day).
    """
    if settings.SUPABASE_SERVICE_ROLE_KEY:
        data = SupabaseDbService.get_calendar_progress(
            current_uid=current_uid,
            year=year,
            month=month,
            mode=mode,
            week_number=week_number,
            tz_offset_minutes=tz_offset_minutes,
            iana_timezone=iana_timezone,
        )
        return CalendarProgressResponse.model_validate(data)

    return await ProgressService.get_calendar_progress(
        session=db,
        patient_uid=current_uid,
        year=year,
        month=month,
        mode=mode,
        week_number=week_number,
        tz_offset_minutes=tz_offset_minutes,
        iana_timezone=iana_timezone,
    )

@router.get("/streak")
async def get_practice_streak(
    tz_offset_minutes: int = Query(0, ge=-720, le=840),
    iana_timezone: Optional[str] = Query(None, max_length=100),
    current_uid: str = Depends(get_current_user_uid),
    db: AsyncSession = Depends(get_db),
):
    """
    Practice streak from the days the child practised (local time):
    current and best streak, this week's days (Mon-Sun) and milestones
    (3, 7, 14, 30, 50, 100 days; earned ones stay earned).
    """
    if settings.SUPABASE_SERVICE_ROLE_KEY:
        return SupabaseDbService.get_practice_streak(
            current_uid, tz_offset_minutes=tz_offset_minutes, iana_timezone=iana_timezone
        )
    return await ProgressService.get_practice_streak(
        db, current_uid, tz_offset_minutes=tz_offset_minutes, iana_timezone=iana_timezone
    )


@router.get("/history", response_model=List[AttemptResponse])
async def get_practice_history(
    alphabet_name: Optional[str] = Query(None),
    level_key: Optional[str] = Query(None, pattern=r"^(words|sentences|fillBlanks|poems|story)$"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_uid: str = Depends(get_current_user_uid),
    db: AsyncSession = Depends(get_db)
):
    """
    Fetch authenticated patient's practice history, strictly scoped to their own UID.
    """
    if settings.SUPABASE_SERVICE_ROLE_KEY:
        history = SupabaseDbService.get_attempt_history(
            current_uid=current_uid,
            alphabet_name=alphabet_name,
            level_key=level_key,
            limit=limit,
            offset=offset
        )
        return [AttemptResponse.model_validate(h) for h in history]

    attempts = await ProgressService.get_history(
        session=db,
        patient_uid=current_uid,
        alphabet_name=alphabet_name,
        level_key=level_key,
        limit=limit,
        offset=offset
    )
    return attempts

@router.delete("/reset", status_code=status.HTTP_200_OK)
async def reset_practice_progress(
    current_uid: str = Depends(get_current_user_uid),
    db: AsyncSession = Depends(get_db)
):
    """
    Reset all practice progress, attempts, and progress events for authenticated user to zero.
    """
    if settings.SUPABASE_SERVICE_ROLE_KEY:
        return SupabaseDbService.reset_progress(current_uid)
    return await ProgressService.reset_progress(db, current_uid)
