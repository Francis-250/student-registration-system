import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _validate_date_of_birth(value: date) -> date:
    if value > date.today():
        raise ValueError("date_of_birth cannot be in the future")
    return value


def _normalize_combination(value: str) -> str:
    return value.upper()


class StudentProfileCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    date_of_birth: date
    gender: str = Field(min_length=1, max_length=30)
    national_id: str = Field(min_length=1, max_length=50)
    district: str = Field(min_length=1, max_length=100)
    address: str = Field(min_length=1, max_length=500)
    previous_school: str = Field(min_length=1, max_length=200)
    completion_year: int = Field(ge=1950, le=2100)
    average_score: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    combination: str = Field(min_length=1, max_length=100)

    @field_validator("date_of_birth")
    @classmethod
    def validate_date_of_birth(cls, value: date) -> date:
        return _validate_date_of_birth(value)

    @field_validator("combination")
    @classmethod
    def normalize_combination(cls, value: str) -> str:
        return _normalize_combination(value)


class StudentProfileUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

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

    @field_validator("date_of_birth")
    @classmethod
    def validate_date_of_birth(cls, value: date | None) -> date | None:
        if value is None:
            return None
        return _validate_date_of_birth(value)

    @field_validator("combination")
    @classmethod
    def normalize_combination(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_combination(value)

    @model_validator(mode="after")
    def require_change(self) -> "StudentProfileUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided")
        return self


class StudentProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    date_of_birth: date
    gender: str
    national_id: str
    district: str
    address: str
    previous_school: str
    completion_year: int
    average_score: Decimal
    combination: str
    created_at: datetime
    updated_at: datetime
