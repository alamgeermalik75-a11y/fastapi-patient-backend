import re
from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.field_rules import (
    CHILD_AGE_MAX,
    CHILD_AGE_MIN,
    CHILD_NAME_MAX,
    PARENT_NAME_MAX,
    clean_name,
    clean_phone,
)


class FocusSoundResponse(BaseModel):
    sound: Optional[str] = None
    alphabet_name: Optional[str] = None
    progress: float = Field(0.0, ge=0.0, le=1.0)
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class ProfileCreateOrUpdate(BaseModel):
    parent_name: str
    child_name: str
    age: Optional[int] = Field(None, ge=CHILD_AGE_MIN, le=CHILD_AGE_MAX, description="Child's age in years")
    phone: str = Field(..., description="Parent's Pakistani mobile number, e.g. 03001234567")
    sound: Optional[str] = Field(None, max_length=10)
    alphabet_name: Optional[str] = Field(None, max_length=50)

    @field_validator("parent_name")
    @classmethod
    def check_parent_name(cls, v: str) -> str:
        return clean_name(v, "Parent's name", PARENT_NAME_MAX)

    @field_validator("child_name")
    @classmethod
    def check_child_name(cls, v: str) -> str:
        return clean_name(v, "Child's name", CHILD_NAME_MAX)

    @field_validator("age", mode="before")
    @classmethod
    def parse_age(cls, v):
        if v is None or v == "":
            return None
        try:
            val = int(v)
            return val
        except (ValueError, TypeError):
            raise ValueError("Age must be a valid integer")

    @field_validator("phone", mode="before")
    @classmethod
    def sanitize_phone(cls, v) -> str:
        if v is None or not str(v).strip():
            raise ValueError("Phone number is required.")
        # Stored the same way for everyone: 03001234567.
        return clean_phone(str(v))

    @field_validator("sound", "alphabet_name")
    @classmethod
    def sanitize_sound(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned if cleaned else None

    @model_validator(mode="after")
    def validate_sound_pair(self):
        if (self.sound and not self.alphabet_name) or (self.alphabet_name and not self.sound):
            raise ValueError("Both 'sound' and 'alphabet_name' must be provided together.")
        return self


class ProfileResponse(BaseModel):
    patient_uid: str
    parent_name: Optional[str] = None
    child_name: Optional[str] = None
    age: Optional[int] = None
    phone: Optional[str] = None
    # Flat focus-sound fields expected by the Flutter app (derived from
    # focus_sound; also exposed nested under focus_sound for compatibility).
    sound: Optional[str] = None
    alphabet_name: Optional[str] = None
    focus_progress: float = 0.0
    focus_sound: Optional[FocusSoundResponse] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}
