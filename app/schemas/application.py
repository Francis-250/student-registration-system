import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ApplicationStatus
from app.schemas.program import ProgramRead


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    program_id: uuid.UUID
    academic_year: str = Field(min_length=4, max_length=20, pattern=r"^\d{4}([/-]\d{4})?$")


class ApplicationHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    from_status: ApplicationStatus | None
    to_status: ApplicationStatus
    changed_by: uuid.UUID
    note: str | None
    created_at: datetime


class ApplicationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    student_id: uuid.UUID
    program_id: uuid.UUID
    academic_year: str
    status: ApplicationStatus
    eligibility_result: dict[str, Any] | None
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    decision_reason: str | None
    created_at: datetime
    updated_at: datetime
    program: ProgramRead
    history: list[ApplicationHistoryRead]
