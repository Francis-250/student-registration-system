import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.models import (
    ACTIVE_APPLICATION_STATUSES,
    Application,
    ApplicationHistory,
    ApplicationStatus,
    Campus,
    Document,
    DocumentType,
    Program,
    StudentProfile,
    User,
)
from app.schemas.application import ApplicationCreate
from app.services import programs as program_service
from app.services.eligibility import evaluate_eligibility

WITHDRAWABLE_STATUSES = (
    ApplicationStatus.DRAFT,
    ApplicationStatus.SUBMITTED,
    ApplicationStatus.UNDER_REVIEW,
)


def _application_query():
    return select(Application).options(
        selectinload(Application.student).selectinload(User.profile),
        selectinload(Application.program).selectinload(Program.campus),
        selectinload(Application.program).selectinload(Program.criteria),
        selectinload(Application.history),
    )


def get_application(db: Session, application_id: uuid.UUID) -> Application:
    application = db.scalar(_application_query().where(Application.id == application_id))
    if application is None:
        raise AppError(404, "application_not_found", "Application not found")
    return application


def get_student_application(db: Session, student: User, application_id: uuid.UUID) -> Application:
    application = get_application(db, application_id)
    if application.student_id != student.id:
        raise AppError(403, "forbidden", "You do not have permission to access this application")
    return application


def list_student_applications(db: Session, student_id: uuid.UUID) -> list[Application]:
    query = (
        _application_query()
        .where(Application.student_id == student_id)
        .order_by(Application.created_at.desc())
    )
    return list(db.scalars(query).all())


def add_history(
    application: Application,
    *,
    from_status: ApplicationStatus | None,
    to_status: ApplicationStatus,
    changed_by: uuid.UUID,
    note: str | None = None,
) -> ApplicationHistory:
    entry = ApplicationHistory(
        application_id=application.id,
        from_status=from_status,
        to_status=to_status,
        changed_by=changed_by,
        note=note,
    )
    application.history.append(entry)
    return entry


def create_application(db: Session, student: User, payload: ApplicationCreate) -> Application:
    program = program_service.get_program(db, payload.program_id)
    if not program.is_active or not program.campus.is_active:
        raise AppError(
            409,
            "program_inactive",
            "This program is not currently available for applications",
        )

    existing = db.scalar(
        select(Application.id).where(
            Application.student_id == student.id,
            Application.academic_year == payload.academic_year,
            Application.status.in_(ACTIVE_APPLICATION_STATUSES),
        )
    )
    if existing is not None:
        raise AppError(
            409,
            "active_application_exists",
            "An active application already exists for this academic year",
            details={"application_id": str(existing)},
        )

    application = Application(
        student_id=student.id,
        program_id=program.id,
        academic_year=payload.academic_year,
        status=ApplicationStatus.DRAFT,
    )
    db.add(application)
    try:
        db.flush()
        add_history(
            application,
            from_status=None,
            to_status=ApplicationStatus.DRAFT,
            changed_by=student.id,
            note="Application created",
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            409,
            "active_application_exists",
            "An active application already exists for this academic year",
        ) from exc
    return get_application(db, application.id)


def submit_application(db: Session, student: User, application_id: uuid.UUID) -> Application:
    application = get_student_application(db, student, application_id)
    if application.status != ApplicationStatus.DRAFT:
        raise AppError(
            409,
            "invalid_status_transition",
            f"Cannot submit an application in status '{application.status.value}'",
        )

    program = application.program
    if not program.is_active:
        raise AppError(409, "program_inactive", "This program is not currently active")
    campus = db.get(Campus, program.campus_id)
    if campus is None or not campus.is_active:
        raise AppError(409, "campus_inactive", "The program's campus is not currently active")

    now = datetime.now(UTC)
    if now < program.application_opens_at or now > program.application_closes_at:
        raise AppError(
            409,
            "application_window_closed",
            "Applications are only accepted inside the program application window",
            details={
                "application_opens_at": program.application_opens_at.isoformat(),
                "application_closes_at": program.application_closes_at.isoformat(),
            },
        )

    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == student.id))
    if profile is None:
        raise AppError(
            422,
            "profile_incomplete",
            "Complete your student profile before submitting an application",
        )

    criteria = program.criteria
    if criteria is None:
        raise AppError(
            409,
            "program_criteria_missing",
            "This program does not have eligibility criteria configured yet",
        )

    document_rows = db.scalars(select(Document.type).where(Document.student_id == student.id)).all()
    present_documents = {
        document.value if isinstance(document, DocumentType) else str(document)
        for document in document_rows
    }
    required_documents = list(criteria.required_documents or [])
    missing_documents = [
        document for document in required_documents if document not in present_documents
    ]
    if missing_documents:
        raise AppError(
            422,
            "missing_required_documents",
            "Upload all required documents before submitting",
            details={"missing": missing_documents},
        )

    snapshot = evaluate_eligibility(profile, criteria, present_documents, now=now)
    from_status = application.status
    application.status = ApplicationStatus.SUBMITTED
    application.eligibility_result = snapshot
    add_history(
        application,
        from_status=from_status,
        to_status=ApplicationStatus.SUBMITTED,
        changed_by=student.id,
        note="Application submitted",
    )
    db.commit()
    return get_application(db, application.id)


def withdraw_application(db: Session, student: User, application_id: uuid.UUID) -> Application:
    application = get_student_application(db, student, application_id)
    if application.status not in WITHDRAWABLE_STATUSES:
        raise AppError(
            409,
            "invalid_status_transition",
            f"Cannot withdraw an application in status '{application.status.value}'",
        )

    from_status = application.status
    application.status = ApplicationStatus.WITHDRAWN
    add_history(
        application,
        from_status=from_status,
        to_status=ApplicationStatus.WITHDRAWN,
        changed_by=student.id,
        note="Application withdrawn by student",
    )
    db.commit()
    return get_application(db, application.id)
