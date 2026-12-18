from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.core.security import get_client_ip, get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    SetPasswordRequest,
    TokenResponse,
    UserResponse,
)
from app.services import auth as auth_service
from app.services.rate_limit import rate_limiter

router = APIRouter()


def _user_response(user: User) -> UserResponse:
    return UserResponse.model_validate(user)


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> RegisterResponse:
    limiter_key = f"register:{get_client_ip(request)}"
    rate_limiter.hit(
        limiter_key,
        settings.rate_limit_registration_attempts,
        settings.rate_limit_registration_window_seconds,
    )

    user, setup_token, expires_at = auth_service.register_student(db, payload)
    return RegisterResponse(
        id=user.id,
        registration_number=user.registration_number or "",
        setup_token=setup_token,
        setup_token_expires_at=expires_at,
        profile_completed=user.profile_completed,
        message="Registration successful. Use the setup token to set your password.",
    )


@router.post("/set-password", response_model=MessageResponse)
def set_password(
    payload: SetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageResponse:
    limiter_key = (
        f"set-password:{get_client_ip(request)}:{payload.registration_number.strip().lower()}"
    )
    rate_limiter.hit(
        limiter_key,
        settings.rate_limit_password_setup_attempts,
        settings.rate_limit_password_setup_window_seconds,
    )

    auth_service.set_password(
        db,
        payload.registration_number,
        payload.setup_token,
        payload.password,
    )
    return MessageResponse(message="Password set successfully. You can now log in.")


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    limiter_key = f"login:{get_client_ip(request)}:{payload.identifier.strip().lower()}"
    rate_limiter.check(
        limiter_key,
        settings.rate_limit_login_attempts,
        settings.rate_limit_login_window_seconds,
    )

    try:
        user = auth_service.authenticate_user(db, payload.identifier, payload.password)
    except AppError as exc:
        if exc.status_code == 401:
            rate_limiter.record(limiter_key, settings.rate_limit_login_window_seconds)
        raise

    rate_limiter.reset(limiter_key)
    tokens = auth_service.create_session_tokens(db, user)
    return TokenResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        expires_in=tokens.expires_in,
        refresh_expires_at=tokens.refresh_expires_at,
        user=_user_response(user),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user, tokens = auth_service.refresh_session(db, payload.refresh_token)
    return TokenResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        expires_in=tokens.expires_in,
        refresh_expires_at=tokens.refresh_expires_at,
        user=_user_response(user),
    )


@router.post("/logout", response_model=MessageResponse)
def logout(
    payload: LogoutRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    auth_service.logout(db, current_user, payload.refresh_token if payload else None)
    return MessageResponse(message="Logged out successfully.")


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return _user_response(current_user)


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    auth_service.change_password(
        db,
        current_user,
        payload.current_password,
        payload.new_password,
    )
    return MessageResponse(
        message="Password changed successfully. Please log in again on other devices."
    )
