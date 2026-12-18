import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.application import ApplicationRead
from app.schemas.document import DocumentRead
from app.schemas.profile import StudentProfileRead
from app.services.passwords import validate_password_policy


class StudentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    registration_number: str | None
    full_name: str
    email: str
    phone: str
    is_active: bool
    profile_completed: bool


class AdminApplicationRead(ApplicationRead):
    student: StudentSummary


class AdminApplicationDetail(AdminApplicationRead):
    profile: StudentProfileRead | None = None
    documents: list[DocumentRead] = Field(default_factory=list)


class AdminApplicationList(BaseModel):
    items: list[AdminApplicationRead]
    total: int
    page: int
    page_size: int
    pages: int


class ApproveRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    override_reason: str | None = Field(default=None, min_length=1, max_length=1000)

    @field_validator("override_reason")
    @classmethod
    def blank_to_none(cls, value: str | None) -> str | None:
        return value or None


class RejectRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(min_length=1, max_length=1000)


class AdminCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str = Field(min_length=5, max_length=30)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return validate_password_policy(value)


class SetupTokenResponse(BaseModel):
    user_id: uuid.UUID
    registration_number: str
    setup_token: str
    setup_token_expires_at: datetime
    message: str = "New password setup token issued. Previous unused tokens are invalid."


class TotalsStats(BaseModel):
    students: int
    admins: int
    super_admins: int
    campuses: int
    programs: int
    applications: int


class ProgramApplicationStats(BaseModel):
    program_id: uuid.UUID
    program_name: str
    program_code: str
    academic_year: str
    capacity: int
    approved: int
    remaining_capacity: int
    submitted: int
    under_review: int


class StatisticsResponse(BaseModel):
    totals: TotalsStats
    applications_by_status: dict[str, int]
    by_program: list[ProgramApplicationStats]
