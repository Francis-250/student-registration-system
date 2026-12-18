from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import require_student
from app.db.session import get_db
from app.models import StudentProfile, User
from app.schemas.profile import (
    StudentProfileCreate,
    StudentProfileRead,
    StudentProfileUpdate,
)
from app.services import profiles as profile_service

router = APIRouter()


@router.get("", response_model=StudentProfileRead)
def get_profile(
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> StudentProfile:
    return profile_service.get_profile(db, current_user)


@router.post("", response_model=StudentProfileRead, status_code=201)
def create_profile(
    payload: StudentProfileCreate,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> StudentProfile:
    return profile_service.create_profile(db, current_user, payload)


@router.patch("", response_model=StudentProfileRead)
def update_profile(
    payload: StudentProfileUpdate,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> StudentProfile:
    return profile_service.update_profile(db, current_user, payload)
