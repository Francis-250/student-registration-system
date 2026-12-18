from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import ApplicationStatus
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.campus import Program
    from app.models.user import User

_ACTIVE_STATUS_SQL = "status IN ('draft', 'submitted', 'under_review', 'approved')"


class Application(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "applications"
    __table_args__ = (
        Index(
            "uq_applications_active_student_year",
            "student_id",
            "academic_year",
            unique=True,
            postgresql_where=text(_ACTIVE_STATUS_SQL),
        ),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    program_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("programs.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    academic_year: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    status: Mapped[ApplicationStatus] = mapped_column(
        SAEnum(
            ApplicationStatus,
            name="status",
            native_enum=False,
            length=20,
            values_callable=lambda items: [item.value for item in items],
        ),
        nullable=False,
        default=ApplicationStatus.DRAFT,
        server_default=ApplicationStatus.DRAFT.value,
        index=True,
    )
    eligibility_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    student: Mapped[User] = relationship(back_populates="applications", foreign_keys=[student_id])
    reviewer: Mapped[User | None] = relationship(
        back_populates="reviewed_applications", foreign_keys=[reviewed_by]
    )
    program: Mapped[Program] = relationship(back_populates="applications")
    history: Mapped[list[ApplicationHistory]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
        order_by="ApplicationHistory.created_at",
    )


class ApplicationHistory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "application_history"

    application_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_status: Mapped[ApplicationStatus | None] = mapped_column(
        SAEnum(
            ApplicationStatus,
            name="from_status",
            native_enum=False,
            length=20,
            values_callable=lambda items: [item.value for item in items],
        ),
        nullable=True,
    )
    to_status: Mapped[ApplicationStatus] = mapped_column(
        SAEnum(
            ApplicationStatus,
            name="to_status",
            native_enum=False,
            length=20,
            values_callable=lambda items: [item.value for item in items],
        ),
        nullable=False,
    )
    changed_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    application: Mapped[Application] = relationship(back_populates="history")
    changed_by_user: Mapped[User] = relationship(foreign_keys=[changed_by])
