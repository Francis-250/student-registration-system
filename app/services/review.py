import uuid
from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.models import (
    Application,
    ApplicationStatus,
    Campus,
    Document,
    Program,
    StudentProfile,
    User,
    UserRole,
)
from app.schemas.admin import (
    AdminApplicationDetail,
    AdminApplicationRead,
    ApproveRequest,
    ProgramApplicationStats,
    RejectRequest,
    StatisticsResponse,
    TotalsStats,
)
from app.schemas.document import DocumentRead
from app.schemas.profile import StudentProfileRead
from app.services import applications as application_service

_EAGER_OPTIONS = (
    selectinload(Application.student).selectinload(User.profile),
    selectinload(Application.program).selectinload(Program.campus),
    selectinload(Application.program).selectinload(Program.criteria),
    selectinload(Application.history),
)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_applications(
    db: Session,
    *,
    status: ApplicationStatus | None = None,
    program_id: uuid.UUID | None = None,
    campus_id: uuid.UUID | None = None,
    academic_year: str | None = None,
    eligible: bool | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Application], int]:
    base = select(Application).join(Program, Application.program_id == Program.id)

    if campus_id is not None:
        base = base.where(Program.campus_id == campus_id)
    if program_id is not None:
        base = base.where(Application.program_id == program_id)
    if status is not None:
        base = base.where(Application.status == status)
    if academic_year and academic_year.strip():
        base = base.where(Application.academic_year == academic_year.strip())
    if eligible is not None:
        base = base.where(
            Application.eligibility_result["eligible"].astext == ("true" if eligible else "false")
        )
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        base = base.join(User, Application.student_id == User.id).where(
            or_(
                User.full_name.ilike(pattern, escape="\\"),
                User.email.ilike(pattern, escape="\\"),
                User.registration_number.ilike(pattern, escape="\\"),
            )
        )

    total = db.scalar(select(func.count()).select_from(base.order_by(None).subquery())) or 0

    query = (
        base.options(*_EAGER_OPTIONS)
        .order_by(Application.created_at.desc(), Application.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(db.scalars(query).all()), total


def _lock_application(db: Session, application_id: uuid.UUID) -> Application:
    application = db.scalar(
        select(Application).where(Application.id == application_id).with_for_update()
    )
    if application is None:
        raise AppError(404, "application_not_found", "Application not found")
    return application


def get_application_detail(db: Session, application_id: uuid.UUID) -> AdminApplicationDetail:
    application = application_service.get_application(db, application_id)
    base = AdminApplicationRead.model_validate(application)
    profile = db.scalar(
        select(StudentProfile).where(StudentProfile.user_id == application.student_id)
    )
    documents = list(
        db.scalars(
            select(Document)
            .where(Document.student_id == application.student_id)
            .order_by(Document.created_at, Document.type)
        ).all()
    )
    return AdminApplicationDetail(
        **base.model_dump(),
        profile=StudentProfileRead.model_validate(profile) if profile else None,
        documents=[DocumentRead.model_validate(document) for document in documents],
    )


def _admin_application_read(db: Session, application_id: uuid.UUID) -> AdminApplicationRead:
    return AdminApplicationRead.model_validate(
        application_service.get_application(db, application_id)
    )


def start_review(db: Session, admin: User, application_id: uuid.UUID) -> AdminApplicationRead:
    application = _lock_application(db, application_id)
    if application.status != ApplicationStatus.SUBMITTED:
        raise AppError(
            409,
            "invalid_status_transition",
            f"Cannot start review for an application in status '{application.status.value}'",
        )

    from_status = application.status
    application.status = ApplicationStatus.UNDER_REVIEW
    application_service.add_history(
        application,
        from_status=from_status,
        to_status=ApplicationStatus.UNDER_REVIEW,
        changed_by=admin.id,
        note="Review started",
    )
    db.commit()
    return _admin_application_read(db, application.id)


def approve_application(
    db: Session, admin: User, application_id: uuid.UUID, payload: ApproveRequest
) -> AdminApplicationRead:
    application = _lock_application(db, application_id)
    if application.status != ApplicationStatus.UNDER_REVIEW:
        raise AppError(
            409,
            "invalid_status_transition",
            f"Cannot approve an application in status '{application.status.value}'",
        )

    program = db.scalar(
        select(Program).where(Program.id == application.program_id).with_for_update()
    )
    if program is None:
        raise AppError(404, "program_not_found", "Program not found")

    eligibility = application.eligibility_result or {}
    eligible = bool(eligibility.get("eligible", False))
    override_reason = payload.override_reason
    if not eligible and not override_reason:
        raise AppError(
            422,
            "override_reason_required",
            "An override reason is required to approve an application that failed eligibility",
        )

    approved_count = (
        db.scalar(
            select(func.count())
            .select_from(Application)
            .where(
                Application.program_id == program.id,
                Application.academic_year == application.academic_year,
                Application.status == ApplicationStatus.APPROVED,
            )
        )
        or 0
    )
    if approved_count >= program.capacity:
        raise AppError(
            409,
            "program_capacity_full",
            "Program capacity has been reached for this academic year",
            details={
                "program_id": str(program.id),
                "academic_year": application.academic_year,
                "capacity": program.capacity,
                "approved": approved_count,
            },
        )

    now = datetime.now(UTC)
    from_status = application.status
    application.status = ApplicationStatus.APPROVED
    application.reviewed_by = admin.id
    application.reviewed_at = now
    application.decision_reason = override_reason if not eligible else None
    note = "Application approved"
    if not eligible:
        note = f"Application approved with eligibility override: {override_reason}"
    application_service.add_history(
        application,
        from_status=from_status,
        to_status=ApplicationStatus.APPROVED,
        changed_by=admin.id,
        note=note,
    )
    db.commit()
    return _admin_application_read(db, application.id)


def reject_application(
    db: Session, admin: User, application_id: uuid.UUID, payload: RejectRequest
) -> AdminApplicationRead:
    application = _lock_application(db, application_id)
    if application.status != ApplicationStatus.UNDER_REVIEW:
        raise AppError(
            409,
            "invalid_status_transition",
            f"Cannot reject an application in status '{application.status.value}'",
        )

    now = datetime.now(UTC)
    from_status = application.status
    application.status = ApplicationStatus.REJECTED
    application.reviewed_by = admin.id
    application.reviewed_at = now
    application.decision_reason = payload.reason
    application_service.add_history(
        application,
        from_status=from_status,
        to_status=ApplicationStatus.REJECTED,
        changed_by=admin.id,
        note=f"Application rejected: {payload.reason}",
    )
    db.commit()
    return _admin_application_read(db, application.id)


def get_statistics(db: Session) -> StatisticsResponse:
    role_counts = {
        role: count
        for role, count in db.execute(select(User.role, func.count()).group_by(User.role)).all()
    }
    totals = TotalsStats(
        students=role_counts.get(UserRole.STUDENT, 0),
        admins=role_counts.get(UserRole.ADMIN, 0),
        super_admins=role_counts.get(UserRole.SUPER_ADMIN, 0),
        campuses=db.scalar(select(func.count()).select_from(Campus)) or 0,
        programs=db.scalar(select(func.count()).select_from(Program)) or 0,
        applications=db.scalar(select(func.count()).select_from(Application)) or 0,
    )

    applications_by_status = {status.value: 0 for status in ApplicationStatus}
    for status, count in db.execute(
        select(Application.status, func.count()).group_by(Application.status)
    ).all():
        key = status.value if isinstance(status, ApplicationStatus) else str(status)
        applications_by_status[key] = count

    rows = db.execute(
        select(
            Program.id,
            Program.name,
            Program.code,
            Program.capacity,
            Application.academic_year,
            Application.status,
            func.count(),
        )
        .select_from(Application)
        .join(Program, Application.program_id == Program.id)
        .group_by(
            Program.id,
            Program.name,
            Program.code,
            Program.capacity,
            Application.academic_year,
            Application.status,
        )
    ).all()

    grouped: dict[tuple[uuid.UUID, str], dict[str, object]] = {}
    for program_id, name, code, capacity, academic_year, status, count in rows:
        entry = grouped.setdefault(
            (program_id, academic_year),
            {
                "program_id": program_id,
                "program_name": name,
                "program_code": code,
                "capacity": capacity,
                "academic_year": academic_year,
                "counts": defaultdict(int),
            },
        )
        key = status.value if isinstance(status, ApplicationStatus) else str(status)
        counts = entry["counts"]
        assert isinstance(counts, defaultdict)
        counts[key] += count

    by_program: list[ProgramApplicationStats] = []
    for entry in sorted(
        grouped.values(), key=lambda item: (str(item["program_name"]), str(item["academic_year"]))
    ):
        counts = entry["counts"]
        assert isinstance(counts, defaultdict)
        capacity = int(entry["capacity"])  # type: ignore[arg-type]
        approved = int(counts.get(ApplicationStatus.APPROVED.value, 0))
        by_program.append(
            ProgramApplicationStats(
                program_id=entry["program_id"],  # type: ignore[arg-type]
                program_name=str(entry["program_name"]),
                program_code=str(entry["program_code"]),
                academic_year=str(entry["academic_year"]),
                capacity=capacity,
                approved=approved,
                remaining_capacity=max(capacity - approved, 0),
                submitted=int(counts.get(ApplicationStatus.SUBMITTED.value, 0)),
                under_review=int(counts.get(ApplicationStatus.UNDER_REVIEW.value, 0)),
            )
        )

    return StatisticsResponse(
        totals=totals,
        applications_by_status=applications_by_status,
        by_program=by_program,
    )
