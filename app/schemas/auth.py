import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.enums import UserRole
from app.services.passwords import validate_password_policy

_PROFILE_FIELDS = (
    "date_of_birth",
    "gender",
    "national_id",
    "district",
    "address",
    "previous_school",
    "completion_year",
    "average_score",
    "combination",
)


class RegisterRequest(BaseModel):
    """Public registration. Profile details are optional, but if any are sent all are required."""

    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str = Field(min_length=5, max_length=30)

    date_of_birth: date | None = None
    gender: str | None = Field(default=None, min_length=1, max_length=30)
    national_id: str | None = Field(default=None, min_length=1, max_length=50)
    district: str | None = Field(default=None, min_length=1, max_length=100)
    address: str | None = Field(default=None, min_length=1, max_length=500)
    previous_school: str | None = Field(default=None, min_length=1, max_length=200)
    completion_year: int | None = Field(default=None, ge=1950, le=2100)
    average_score: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2
    )
    combination: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("date_of_birth")
    @classmethod
    def validate_date_of_birth(cls, value: date | None) -> date | None:
        if value is not None and value > date.today():
            raise ValueError("date_of_birth cannot be in the future")
        return value

    @model_validator(mode="after")
    def validate_profile_completeness(self) -> "RegisterRequest":
        provided = [field for field in _PROFILE_FIELDS if getattr(self, field) is not None]
        if provided and len(provided) != len(_PROFILE_FIELDS):
            missing = [field for field in _PROFILE_FIELDS if getattr(self, field) is None]
            raise ValueError(
                "Academic profile details must be complete when provided; missing: "
                + ", ".join(missing)
            )
        return self

    @property
    def has_profile(self) -> bool:
        return self.date_of_birth is not None


class SetPasswordRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    registration_number: str = Field(min_length=1, max_length=20)
    setup_token: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return validate_password_policy(value)


class LoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    identifier: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=4096)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=4096)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        return validate_password_policy(value)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    registration_number: str | None
    full_name: str
    email: str
    phone: str
    role: UserRole
    is_active: bool
    has_password: bool
    profile_completed: bool
    created_at: datetime
    updated_at: datetime


class RegisterResponse(BaseModel):
    id: uuid.UUID
    registration_number: str
    setup_token: str
    setup_token_expires_at: datetime
    profile_completed: bool
    message: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    refresh_expires_at: datetime
    user: UserResponse


class MessageResponse(BaseModel):
    message: str
