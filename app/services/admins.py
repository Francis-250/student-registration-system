import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import RefreshToken, User, UserRole
from app.schemas.admin import AdminCreate
from app.services import auth as auth_service
from app.services.passwords import hash_password


def create_admin(db: Session, payload: AdminCreate) -> User:
    email = payload.email.strip().lower()
    phone = payload.phone.strip()

    existing = db.scalar(select(User).where((User.email == email) | (User.phone == phone)))
    if existing is not None:
        if existing.email == email:
            raise AppError(409, "email_already_registered", "Email is already registered")
        raise AppError(409, "phone_already_registered", "Phone number is already registered")

    admin = User(
        full_name=payload.full_name,
        email=email,
        phone=phone,
        role=UserRole.ADMIN,
        is_active=True,
        password_hash=hash_password(payload.password),
    )
    db.add(admin)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            409, "admin_conflict", "Email or phone number is already registered"
        ) from exc
    db.refresh(admin)
    return admin


def list_admins(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User).where(User.role == UserRole.ADMIN).order_by(User.created_at, User.email)
        ).all()
    )


def deactivate_admin(db: Session, admin_id: uuid.UUID) -> User:
    admin = db.scalar(
        select(User).where(User.id == admin_id, User.role == UserRole.ADMIN).with_for_update()
    )
    if admin is None:
        raise AppError(404, "admin_not_found", "Admin not found")

    now = datetime.now(UTC)
    admin.is_active = False
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == admin.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()
    db.refresh(admin)
    return admin


def issue_setup_token_for_student(db: Session, student_id: uuid.UUID) -> tuple[User, str, datetime]:
    student = db.get(User, student_id)
    if student is None or student.role != UserRole.STUDENT:
        raise AppError(404, "student_not_found", "Student not found")
    if not student.is_active:
        raise AppError(409, "account_inactive", "Student account is inactive")

    raw_token, expires_at = auth_service.issue_setup_token(db, student)
    return student, raw_token, expires_at
