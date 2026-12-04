from typing import Optional
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.models.profile import Profile, FocusSound
from app.schemas.profile import ProfileCreateOrUpdate
from app.core.exceptions import NotFoundException, BadRequestException, AppException

class ProfileService:
    @staticmethod
    async def get_profile(session: AsyncSession, patient_uid: str) -> Profile:
        stmt = (
            select(Profile)
            .where(Profile.patient_uid == patient_uid)
            .options(selectinload(Profile.focus_sound))
        )
        result = await session.execute(stmt)
        profile = result.scalar_one_or_none()
        if not profile:
            raise NotFoundException("Profile not found")
        return profile

    @staticmethod
    async def upsert_profile(
        session: AsyncSession,
        patient_uid: str,
        data: ProfileCreateOrUpdate
    ) -> Profile:
        stmt = (
            select(Profile)
            .where(Profile.patient_uid == patient_uid)
            .options(selectinload(Profile.focus_sound))
        )
        result = await session.execute(stmt)
        profile = result.scalar_one_or_none()

        if profile:
            # Update existing profile
            profile.parent_name = data.parent_name
            profile.child_name = data.child_name
            if data.phone is not None:
                profile.phone = data.phone
            if data.age is not None:
                profile.age = data.age

            # Update or preserve focus sound
            if data.sound and data.alphabet_name:
                if profile.focus_sound:
                    # Update sound and alphabet but PRESERVE existing progress
                    profile.focus_sound.sound = data.sound
                    profile.focus_sound.alphabet_name = data.alphabet_name
                else:
                    focus = FocusSound(
                        patient_uid=patient_uid,
                        sound=data.sound,
                        alphabet_name=data.alphabet_name,
                        progress=0.0
                    )
                    session.add(focus)
                    profile.focus_sound = focus
        else:
            # Create new profile
            profile = Profile(
                patient_uid=patient_uid,
                parent_name=data.parent_name,
                child_name=data.child_name,
                age=data.age,
                phone=data.phone
            )
            session.add(profile)
            await session.flush()

            if data.sound and data.alphabet_name:
                focus = FocusSound(
                    patient_uid=patient_uid,
                    sound=data.sound,
                    alphabet_name=data.alphabet_name,
                    progress=0.0
                )
                session.add(focus)
                profile.focus_sound = focus

        await session.commit()

        # Re-query clean committed profile with eager-loaded focus_sound
        return await ProfileService.get_profile(session, patient_uid)

    @staticmethod
    async def delete_profile(session: AsyncSession, patient_uid: str) -> bool:
        from app.models.attempt import Attempt, ProgressEvent, AttemptHistoryLog
        from app.models.notification import Notification
        from app.models.appointment import Appointment
        from app.models.rating import Rating
        from app.models.therapist import Patient, PatientRequest

        uid = (patient_uid or "").strip()
        if not uid:
            raise BadRequestException("Authenticated patient UID is required.")

        try:
            await session.execute(delete(AttemptHistoryLog).where(AttemptHistoryLog.patient_uid == uid))
            await session.execute(delete(ProgressEvent).where(ProgressEvent.patient_uid == uid))
            await session.execute(delete(Attempt).where(Attempt.patient_uid == uid))
            await session.execute(delete(FocusSound).where(FocusSound.patient_uid == uid))
            await session.execute(delete(Notification).where(Notification.patient_uid == uid))
            await session.execute(delete(PatientRequest).where(PatientRequest.patient_uid == uid))
            await session.execute(delete(Patient).where(Patient.patient_uid == uid))
            await session.execute(delete(Appointment).where(Appointment.patient_uid == uid))
            await session.execute(delete(Rating).where(Rating.patient_uid == uid))

            stmt = select(Profile).where(Profile.patient_uid == uid)
            result = await session.execute(stmt)
            profile = result.scalar_one_or_none()
            if profile:
                await session.delete(profile)
            await session.commit()
        except AppException:
            await session.rollback()
            raise
        except Exception as e:
            await session.rollback()
            raise AppException(status_code=500, detail="Failed to delete patient profile safely.") from e
        return True
