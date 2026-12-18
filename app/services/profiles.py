import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import Application, ApplicationStatus, StudentProfile, User
from app.schemas.profile import StudentProfileCreate, StudentProfileUpdate

LOCKING_STATUSES = (ApplicationStatus.SUBMITTED, ApplicationStatus.UNDER_REVIEW)


def has_pending_application(db: Session, student_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(Application.id)
            .where(
                Application.student_id == student_id,
                Application.status.in_(LOCKING_STATUSES),
            )
            .limit(1)
        )
        is not None
    )


def ensure_profile_unlocked(db: Session, student: User) -> None:
    if has_pending_application(db, student.id):
        raise AppError(
            409,
            "profile_locked",
            "Profile is locked until the pending application receives a decision",
        )


def get_profile(db: Session, student: User) -> StudentProfile:
    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == student.id))
    if profile is None:
        raise AppError(404, "profile_not_found", "Student profile not found")
    return profile


def create_profile(db: Session, student: User, payload: StudentProfileCreate) -> StudentProfile:
    ensure_profile_unlocked(db, student)
    existing = db.scalar(select(StudentProfile.id).where(StudentProfile.user_id == student.id))
    if existing is not None:
        raise AppError(409, "profile_already_exists", "Student profile already exists")

    national_id_owner = db.scalar(
        select(StudentProfile.id).where(StudentProfile.national_id == payload.national_id)
    )
    if national_id_owner is not None:
        raise AppError(409, "national_id_already_registered", "National ID is already registered")

    profile = StudentProfile(user_id=student.id, **payload.model_dump())
    db.add(profile)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "profile_conflict", "Student profile could not be created") from exc
    db.refresh(profile)
    return profile


def update_profile(db: Session, student: User, payload: StudentProfileUpdate) -> StudentProfile:
    profile = get_profile(db, student)
    ensure_profile_unlocked(db, student)
    updates = {
        key: value
        for key, value in payload.model_dump(exclude_unset=True).items()
        if value is not None
    }
    if not updates:
        return profile

    if "national_id" in updates and updates["national_id"] != profile.national_id:
        owner = db.scalar(
            select(StudentProfile.id).where(StudentProfile.national_id == updates["national_id"])
        )
        if owner is not None:
            raise AppError(
                409, "national_id_already_registered", "National ID is already registered"
            )

    for key, value in updates.items():
        setattr(profile, key, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "profile_conflict", "Student profile could not be updated") from exc
    db.refresh(profile)
    return profile
