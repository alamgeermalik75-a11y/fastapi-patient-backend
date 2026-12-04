import uuid
from sqlalchemy import Column, String, Integer, Boolean, Date, DateTime, ForeignKey, CheckConstraint, Index, UniqueConstraint, func
from sqlalchemy.orm import relationship
from app.core.database import Base

class Attempt(Base):
    __tablename__ = "attempts"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    patient_uid = Column(String, ForeignKey("profiles.patient_uid", ondelete="CASCADE"), nullable=False, index=True)
    item_id = Column(String, nullable=False)
    alphabet_name = Column(String, nullable=False)
    level_key = Column(String, nullable=False)
    score = Column(Integer, nullable=False)
    attempted_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("score >= 0 AND score <= 100", name="check_attempt_score_range"),
        CheckConstraint(
            "level_key IN ('words', 'sentences', 'fillBlanks', 'poems', 'story')",
            name="check_attempt_level_key"
        ),
        UniqueConstraint("patient_uid", "item_id", "alphabet_name", "level_key", name="uq_attempts_patient_item"),
        Index("idx_attempts_patient_alphabet", "patient_uid", "alphabet_name"),
        Index("idx_attempts_patient_timestamp", "patient_uid", "attempted_at"),
    )

    profile = relationship("Profile", back_populates="attempts")

    @property
    def is_passed(self) -> bool:
        return self.score >= 70


class ProgressEvent(Base):
    __tablename__ = "progress_events"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    patient_uid = Column(String, ForeignKey("profiles.patient_uid", ondelete="CASCADE"), nullable=False, index=True)
    item_id = Column(String, nullable=False)
    alphabet_name = Column(String, nullable=False)
    level_key = Column(String, nullable=False)
    previous_score = Column(Integer, nullable=False)
    new_score = Column(Integer, nullable=False)
    progress_earned = Column(Integer, nullable=False)
    earned_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("idx_progress_events_patient_earned_at", "patient_uid", "earned_at"),
    )

    profile = relationship("Profile", back_populates="progress_events")


class AttemptHistoryLog(Base):
    __tablename__ = "attempt_history_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    patient_uid = Column(String, nullable=False, index=True)
    item_id = Column(String, nullable=False)
    alphabet_name = Column(String, nullable=False)
    level_key = Column(String, nullable=False)
    score = Column(Integer, nullable=False)
    passed = Column(Boolean, nullable=False, default=False)
    client_timestamp = Column(DateTime(timezone=True), nullable=True)
    tz_offset_minutes = Column(Integer, nullable=False, default=0)
    iana_timezone = Column(String, nullable=True)
    effective_local_date = Column(Date, nullable=False)
    idempotency_key = Column(String, nullable=True)
    source = Column(String, nullable=False, default="live")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("score >= 0 AND score <= 100", name="check_history_log_score_range"),
        UniqueConstraint("patient_uid", "idempotency_key", name="uq_history_logs_patient_idempotency"),
        Index("idx_history_logs_patient_date", "patient_uid", "effective_local_date", "created_at"),
    )
