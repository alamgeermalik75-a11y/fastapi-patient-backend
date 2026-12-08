from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import get_current_user_uid
from app.schemas.patient import PatientResponse
from app.services.patient_service import PatientService
from app.services.supabase_db_service import SupabaseDbService
from app.config import settings
from app.core.exceptions import ForbiddenException

router = APIRouter(prefix="/patients", tags=["Patients"])

# A therapist link is created only when the therapist accepts the parent's
# request (POST /therapists/request). Parents can't write doctor_id themselves.
_LINK_ONLY_BY_REQUEST = (
    "You can't link a therapist directly. Send a request from the therapist's page; "
    "you are linked when the therapist accepts it."
)


@router.post("", status_code=status.HTTP_403_FORBIDDEN)
async def create_patient_record(current_uid: str = Depends(get_current_user_uid)):
    raise ForbiddenException(_LINK_ONLY_BY_REQUEST)


@router.get("/me", response_model=PatientResponse)
async def get_my_patient_record(
    current_uid: str = Depends(get_current_user_uid),
    db: AsyncSession = Depends(get_db)
):
    """
    Fetch the currently authenticated patient's clinical link and doctor information.
    Strictly isolated to authenticated user's ID.
    """
    if settings.SUPABASE_SERVICE_ROLE_KEY:
        res = SupabaseDbService.get_patient_me(current_uid)
        return PatientResponse.model_validate(res)

    return await PatientService.get_patient_me(db, current_uid)


@router.put("/me", status_code=status.HTTP_403_FORBIDDEN)
async def update_my_patient_record(current_uid: str = Depends(get_current_user_uid)):
    raise ForbiddenException(_LINK_ONLY_BY_REQUEST)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_patient_record(
    current_uid: str = Depends(get_current_user_uid),
    db: AsyncSession = Depends(get_db)
):
    """
    Unregister from the linked therapist (same effect as DELETE /therapists/my-doctor).
    """
    if settings.SUPABASE_SERVICE_ROLE_KEY:
        SupabaseDbService.delete_patient_me(current_uid)
        return None

    await PatientService.delete_patient_me(db, current_uid)
    return None
