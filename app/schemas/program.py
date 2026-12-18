import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import DocumentType


def _require_timezone(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Datetime must include a timezone offset")
    return value


def _normalize_code(value: str) -> str:
    return value.upper()


class ProgramCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    campus_id: uuid.UUID
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=2, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")
    capacity: int = Field(ge=1)
    application_opens_at: datetime
    application_closes_at: datetime

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return _normalize_code(value)

    @field_validator("application_opens_at", "application_closes_at")
    @classmethod
    def validate_timezone(cls, value: datetime) -> datetime:
        return _require_timezone(value)

    @model_validator(mode="after")
    def validate_window(self) -> "ProgramCreate":
        if self.application_closes_at <= self.application_opens_at:
            raise ValueError("application_closes_at must be after application_opens_at")
        return self


class ProgramUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    campus_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=200)
    code: str | None = Field(default=None, min_length=2, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")
    capacity: int | None = Field(default=None, ge=1)
    application_opens_at: datetime | None = None
    application_closes_at: datetime | None = None

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_code(value)

    @field_validator("application_opens_at", "application_closes_at")
    @classmethod
    def validate_timezone(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _require_timezone(value)

    @model_validator(mode="after")
    def validate_update(self) -> "ProgramUpdate":
        values = [
            self.campus_id,
            self.name,
            self.code,
            self.capacity,
            self.application_opens_at,
            self.application_closes_at,
        ]
        if all(value is None for value in values):
            raise ValueError("At least one field must be provided")
        if (
            self.application_opens_at is not None
            and self.application_closes_at is not None
            and self.application_closes_at <= self.application_opens_at
        ):
            raise ValueError("application_closes_at must be after application_opens_at")
        return self


class ProgramCriteriaSet(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    min_average_score: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    min_age: int = Field(ge=0, le=120)
    max_age: int | None = Field(default=None, ge=0, le=120)
    allowed_combinations: list[str] = Field(default_factory=list, max_length=100)
    earliest_completion_year: int = Field(ge=1950, le=2100)
    required_documents: list[DocumentType] = Field(default_factory=list, max_length=20)

    @field_validator("allowed_combinations")
    @classmethod
    def normalize_combinations(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        for value in values:
            item = value.strip().upper()
            if not item or len(item) > 100:
                raise ValueError("Combination values must be 1-100 characters")
            if item not in normalized:
                normalized.append(item)
        return normalized

    @field_validator("required_documents")
    @classmethod
    def deduplicate_documents(cls, values: list[DocumentType]) -> list[DocumentType]:
        unique: list[DocumentType] = []
        for value in values:
            if value not in unique:
                unique.append(value)
        return unique

    @model_validator(mode="after")
    def validate_age_range(self) -> "ProgramCriteriaSet":
        if self.max_age is not None and self.max_age < self.min_age:
            raise ValueError("max_age must be greater than or equal to min_age")
        return self


class ProgramCriteriaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    program_id: uuid.UUID
    min_average_score: Decimal
    min_age: int
    max_age: int | None
    allowed_combinations: list[str]
    earliest_completion_year: int
    required_documents: list[str]
    created_at: datetime
    updated_at: datetime


class CampusSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str
    district: str
    is_active: bool


class ProgramRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    campus_id: uuid.UUID
    name: str
    code: str
    capacity: int
    application_opens_at: datetime
    application_closes_at: datetime
    is_active: bool
    created_at: datetime
    updated_at: datetime
    campus: CampusSummary
    criteria: ProgramCriteriaRead | None
