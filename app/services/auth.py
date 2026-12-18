import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.models import (
    PasswordSetupToken,
    RefreshToken,
    StudentProfile,
    User,
    UserRole,
)
from app.schemas.auth import RegisterRequest
from app.services.passwords import hash_password, password_needs_rehash, verify_password
from app.utils.jwt import create_access_token, create_refresh_token, decode_token
from app.utils.tokens import generate_setup_token, hash_token


class SessionTokens:
    def __init__(
        self,
        access_token: str,
        refresh_token: str,
        expires_in: int,
        refresh_expires_at: datetime,
    ) -> None:
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.expires_in = expires_in
        self.refresh_expires_at = refresh_expires_at


def next_registration_number(db: Session) -> str:
    sequence_value = db.execute(text("SELECT nextval('registration_number_seq')")).scalar_one()
    year = datetime.now(UTC).year
    return f"REG-{year}-{int(sequence_value):06d}"


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _normalize_phone(phone: str) -> str:
    return phone.strip()


def issue_setup_token(db: Session, user: User, *, commit: bool = True) -> tuple[str, datetime]:
    """Issue a new one-time setup token and invalidate previous unused ones."""
    now = datetime.now(UTC)
    db.execute(
        update(PasswordSetupToken)
        .where(
            PasswordSetupToken.user_id == user.id,
            PasswordSetupToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw_token = generate_setup_token()
    expires_at = now + timedelta(hours=settings.password_setup_token_expire_hours)
    db.add(
        PasswordSetupToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=expires_at,
        )
    )
    if commit:
        db.commit()
    else:
        db.flush()
    return raw_token, expires_at


def register_student(db: Session, payload: RegisterRequest) -> tuple[User, str, datetime]:
    email = _normalize_email(payload.email)
    phone = _normalize_phone(payload.phone)

    existing = db.scalar(select(User).where((User.email == email) | (User.phone == phone)))
    if existing is not None:
        if existing.email == email:
            raise AppError(409, "email_already_registered", "Email is already registered")
        raise AppError(409, "phone_already_registered", "Phone number is already registered")

    if payload.national_id is not None:
        existing_national_id = db.scalar(
            select(StudentProfile.id).where(StudentProfile.national_id == payload.national_id)
        )
        if existing_national_id is not None:
            raise AppError(
                409, "national_id_already_registered", "National ID is already registered"
            )

    registration_number = next_registration_number(db)
    user = User(
        full_name=payload.full_name,
        email=email,
        phone=phone,
        registration_number=registration_number,
        role=UserRole.STUDENT,
        is_active=True,
    )
    db.add(user)

    try:
        db.flush()
        if payload.has_profile:
            profile = StudentProfile(
                user_id=user.id,
                date_of_birth=payload.date_of_birth,
                gender=payload.gender,
                national_id=payload.national_id,
                district=payload.district,
                address=payload.address,
                previous_school=payload.previous_school,
                completion_year=payload.completion_year,
                average_score=payload.average_score,
                combination=payload.combination,
            )
            db.add(profile)
        setup_token, expires_at = issue_setup_token(db, user, commit=False)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            409,
            "registration_conflict",
            "Email, phone or national ID is already registered",
        ) from exc

    db.refresh(user)
    return user, setup_token, expires_at


def set_password(
    db: Session, registration_number: str, setup_token: str, new_password: str
) -> User:
    user = db.scalar(select(User).where(User.registration_number == registration_number.strip()))
    if user is None:
        raise AppError(400, "invalid_setup_token", "Invalid registration number or setup token")

    now = datetime.now(UTC)
    token = db.scalar(
        select(PasswordSetupToken)
        .where(
            PasswordSetupToken.user_id == user.id,
            PasswordSetupToken.token_hash == hash_token(setup_token),
        )
        .with_for_update()
    )
    if token is None or token.used_at is not None or token.expires_at <= now:
        raise AppError(400, "invalid_setup_token", "Invalid or expired setup token")

    if not user.is_active:
        raise AppError(403, "account_inactive", "Account is inactive")

    user.password_hash = hash_password(new_password)
    db.execute(
        update(PasswordSetupToken)
        .where(
            PasswordSetupToken.user_id == user.id,
            PasswordSetupToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, identifier: str, password: str) -> User:
    identifier = identifier.strip()
    if "@" in identifier:
        user = db.scalar(select(User).where(User.email == identifier.lower()))
    else:
        user = db.scalar(select(User).where(User.registration_number == identifier))

    if user is None or user.password_hash is None:
        raise AppError(401, "invalid_credentials", "Invalid login credentials")
    if not verify_password(password, user.password_hash):
        raise AppError(401, "invalid_credentials", "Invalid login credentials")
    if not user.is_active:
        raise AppError(403, "account_inactive", "Account is inactive")

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        db.commit()
        db.refresh(user)
    return user


def create_session_tokens(db: Session, user: User) -> SessionTokens:
    access = create_access_token(str(user.id), user.role.value)
    refresh = create_refresh_token(str(user.id))
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh.token),
            expires_at=refresh.expires_at,
        )
    )
    db.commit()
    return SessionTokens(
        access_token=access.token,
        refresh_token=refresh.token,
        expires_in=settings.access_token_expire_minutes * 60,
        refresh_expires_at=refresh.expires_at,
    )


def refresh_session(db: Session, refresh_token: str) -> tuple[User, SessionTokens]:
    payload = decode_token(refresh_token, expected_type="refresh")
    now = datetime.now(UTC)
    stored = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_token(refresh_token))
        .with_for_update()
    )
    if stored is None or stored.revoked_at is not None or stored.expires_at <= now:
        raise AppError(
            401,
            "invalid_token",
            "Invalid or expired refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except (ValueError, TypeError) as exc:
        raise AppError(401, "invalid_token", "Invalid or expired refresh token") from exc

    if stored.user_id != user_id:
        raise AppError(401, "invalid_token", "Invalid or expired refresh token")

    user = db.get(User, user_id)
    if user is None:
        raise AppError(401, "invalid_token", "Invalid or expired refresh token")
    if not user.is_active:
        raise AppError(403, "account_inactive", "Account is inactive")

    stored.revoked_at = now
    access = create_access_token(str(user.id), user.role.value)
    new_refresh = create_refresh_token(str(user.id))
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(new_refresh.token),
            expires_at=new_refresh.expires_at,
        )
    )
    db.commit()
    db.refresh(user)
    return user, SessionTokens(
        access_token=access.token,
        refresh_token=new_refresh.token,
        expires_in=settings.access_token_expire_minutes * 60,
        refresh_expires_at=new_refresh.expires_at,
    )


def logout(db: Session, user: User, refresh_token: str | None) -> None:
    if not refresh_token:
        return
    stored = db.scalar(
        select(RefreshToken).where(
            RefreshToken.user_id == user.id,
            RefreshToken.token_hash == hash_token(refresh_token),
        )
    )
    if stored is not None and stored.revoked_at is None:
        stored.revoked_at = datetime.now(UTC)
        db.commit()


def change_password(db: Session, user: User, current_password: str, new_password: str) -> None:
    if user.password_hash is None or not verify_password(current_password, user.password_hash):
        raise AppError(400, "invalid_current_password", "Current password is incorrect")
    if verify_password(new_password, user.password_hash):
        raise AppError(
            400,
            "password_unchanged",
            "New password must be different from the current password",
        )

    user.password_hash = hash_password(new_password)
    now = datetime.now(UTC)
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()
