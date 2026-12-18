from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.application import Application


class Campus(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "campuses"

    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    district: Mapped[str] = mapped_column(String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    programs: Mapped[list[Program]] = relationship(
        back_populates="campus", cascade="all, delete-orphan"
    )


class Program(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "programs"
    __table_args__ = (
        CheckConstraint("capacity > 0", name="capacity_positive"),
        CheckConstraint(
            "application_closes_at > application_opens_at",
            name="application_window",
        ),
    )

    campus_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("campuses.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    application_opens_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    application_closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    campus: Mapped[Campus] = relationship(back_populates="programs")
    criteria: Mapped[ProgramCriteria | None] = relationship(
        back_populates="program", uselist=False, cascade="all, delete-orphan"
    )
    applications: Mapped[list[Application]] = relationship(back_populates="program")


class ProgramCriteria(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "program_criteria"
    __table_args__ = (
        CheckConstraint(
            "min_average_score >= 0 AND min_average_score <= 100",
            name="min_average_score_range",
        ),
        CheckConstraint("min_age >= 0", name="min_age_non_negative"),
        CheckConstraint("max_age IS NULL OR max_age >= min_age", name="age_range"),
    )

    program_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("programs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    min_average_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    min_age: Mapped[int] = mapped_column(Integer, nullable=False)
    max_age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    allowed_combinations: Mapped[list[str]] = mapped_column(
        ARRAY(String(100)), nullable=False, default=list
    )
    earliest_completion_year: Mapped[int] = mapped_column(Integer, nullable=False)
    required_documents: Mapped[list[str]] = mapped_column(
        ARRAY(String(30)), nullable=False, default=list
    )

    program: Mapped[Program] = relationship(back_populates="criteria")
