import uuid
from datetime import datetime
from typing import Dict, Any
from zoneinfo import ZoneInfo
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.therapist import Patient, Therapist, PatientRequest
from app.models.appointment import Appointment
from app.models.profile import Profile
from app.schemas.patient import PatientCreate, PatientUpdate, PatientResponse
from app.schemas.therapist import TherapistResponse
from app.core.exceptions import NotFoundException, BadRequestException, ConflictException


class PatientService:
    @staticmethod
    async def get_patient_me(
        session: AsyncSession,
        current_uid: str
    ) -> PatientResponse:
        stmt = select(Patient).where(Patient.patient_uid == current_uid)
        patient = (await session.execute(stmt)).scalar_one_or_none()
        if not patient:
            raise NotFoundException("Patient record not found. You are not currently registered with a therapist.")

        doctor_stmt = select(Therapist).where(Therapist.id == patient.doctor_id)
        doctor = (await session.execute(doctor_stmt)).scalar_one_or_none()

        return PatientResponse(
            id=patient.id,
            doctor_id=patient.doctor_id,
            patient_uid=patient.patient_uid,
            name=patient.name,
            age=patient.age,
            phone=patient.phone,
            parent_email=patient.parent_email,
            accuracy=float(patient.accuracy or 0.0),
            doctor=TherapistResponse.model_validate(doctor) if doctor else None,
            created_at=patient.created_at,
            updated_at=patient.updated_at
        )

    @staticmethod
    async def delete_patient_me(
        session: AsyncSession,
        current_uid: str
    ) -> None:
        """End the therapist link (local DB mirror of SupabaseDbService._end_doctor_link)."""
        links = (await session.execute(
            select(Patient).where(Patient.patient_uid == current_uid)
        )).scalars().all()
        doctor_ids = {p.doctor_id for p in links}
        for link in links:
            await session.delete(link)

        requests = (await session.execute(
            select(PatientRequest).where(
                and_(
                    PatientRequest.patient_uid == current_uid,
                    PatientRequest.status.in_(["pending", "accepted"]),
                )
            )
        )).scalars().all()
        for req in requests:
            if req.status == "accepted":
                # Kept as history for the therapist's former-patients list.
                req.status = "cancelled"
                doctor_ids.add(req.doctor_id)
            else:
                await session.delete(req)

        if doctor_ids:
            now_pkt = datetime.now(ZoneInfo("Asia/Karachi")).replace(tzinfo=None)
            appts = (await session.execute(
                select(Appointment).where(
                    and_(
                        Appointment.patient_uid == current_uid,
                        Appointment.doctor_id.in_(doctor_ids),
                        Appointment.status.in_(["pending", "confirmed"]),
                    )
                )
            )).scalars().all()
            for appt in appts:
                if datetime.combine(appt.appointment_date, appt.start_time) > now_pkt:
                    appt.status = "cancelled"
                    appt.cancelled_by = "unlink"

        await session.commit()
