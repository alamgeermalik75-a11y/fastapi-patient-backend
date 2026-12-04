from typing import Optional, Dict, Any, List
from datetime import datetime
from pydantic import BaseModel, Field, field_validator

class CreateAttemptRequest(BaseModel):
    item_id: str = Field(..., min_length=1, max_length=100)
    alphabet_name: str = Field(..., min_length=1, max_length=100)
    level_key: str = Field(..., pattern=r"^(words|sentences|fillBlanks|poems|story)$")
    score: int = Field(..., ge=0, le=100)
    client_timestamp: Optional[datetime] = None
    tz_offset_minutes: Optional[int] = Field(default=None, ge=-720, le=840)
    iana_timezone: Optional[str] = Field(default=None, max_length=100)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)

    @field_validator("item_id", "alphabet_name")
    @classmethod
    def sanitize_strings(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty")
        return cleaned

class AttemptResponse(BaseModel):
    id: str
    patient_uid: str
    item_id: str
    alphabet_name: str
    level_key: str
    score: int
    attempted_at: Optional[datetime] = None

    @field_validator("id", mode="before")
    @classmethod
    def coerce_id(cls, v):
        return str(v)

    model_config = {"from_attributes": True}

class AttemptResultResponse(BaseModel):
    attempt: AttemptResponse
    milestone_notification: Optional[str] = None
    sound_mastered: bool = False
    next_sound: Optional[str] = None
    focus_progress: float = 0.0
    # Additional detailed progress state
    category_progress: Optional[float] = None
    alphabet_progress: Optional[float] = None
    overall_progress: Optional[float] = None
    improved: Optional[bool] = None
    progress_earned: Optional[int] = None
    is_category_completed: Optional[bool] = None
    next_category_unlocked: Optional[bool] = None

class CategoryProgressDetail(BaseModel):
    score_percentage: float
    is_completed: bool
    is_unlocked: bool
    total_items: int
    passed_items: int

class ProgressOverviewResponse(BaseModel):
    overall_progress: float
    alphabet_name: str
    alphabet_progress: float
    categories: Dict[str, CategoryProgressDetail]
    daily_progress: float = 0.0
    weekly_progress: float = 0.0
    monthly_progress: float = 0.0
    completed_alphabets: List[str] = []
    daily_history: List[Dict[str, Any]] = []
    weekly_history: List[Dict[str, Any]] = []


class CalendarPeriodStats(BaseModel):
    practised: int = 0
    avg_accuracy: float = 0.0
    passed: int = 0
    course_gained: float = 0.0


class CalendarBarItem(BaseModel):
    label: str
    range_label: str
    start_date: str
    end_date: str
    date: Optional[str] = None
    week_number: Optional[int] = None
    practised: int = 0
    avg_accuracy: float = 0.0
    passed: int = 0
    course_gained: float = 0.0
    progress: float = 0.0


class CalendarMonthOption(BaseModel):
    year: int
    month: int
    label: str


class CalendarWeekOption(BaseModel):
    week_number: int
    label: str
    range_label: str
    start_date: str
    end_date: str


class CalendarProgressResponse(BaseModel):
    year: int
    month: int
    month_label: str
    mode: str
    week_number: Optional[int] = None
    period_start: str
    period_end: str
    period_label: str
    has_any_history: bool = False
    available_months: List[CalendarMonthOption] = []
    available_weeks: List[CalendarWeekOption] = []
    stats: CalendarPeriodStats
    bars: List[CalendarBarItem] = []
