import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import get_current_user, require_student
from app.db.session import get_db
from app.models import Application, ApplicationStatus, User, UserRole
from app.schemas.application import ApplicationCreate, ApplicationRead
from app.services import applications as application_service
from app.services.admission_letters import generate_admission_letter

router = APIRouter()


@router.post("", response_model=ApplicationRead, status_code=201)
def create_application(
    payload: ApplicationCreate,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> Application:
    return application_service.create_application(db, current_user, payload)


@router.get("", response_model=list[ApplicationRead])
def list_my_applications(
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> list[Application]:
    return application_service.list_student_applications(db, current_user.id)


@router.get("/{application_id}", response_model=ApplicationRead)
def get_application(
    application_id: uuid.UUID,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> Application:
    return application_service.get_student_application(db, current_user, application_id)


@router.get("/{application_id}/admission-letter")
def download_admission_letter(
    application_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    application = application_service.get_application(db, application_id)
    if current_user.role == UserRole.STUDENT and application.student_id != current_user.id:
        raise AppError(
            403,
            "forbidden",
            "You do not have permission to download this admission letter",
        )
    if application.status != ApplicationStatus.APPROVED:
        raise AppError(
            409,
            "application_not_approved",
            "Admission letters are only available for approved applications",
        )

    content = generate_admission_letter(application)
    registration_number = (
        application.student.registration_number or str(application.student_id)
    ).replace('"', "")
    filename = f"admission-letter-{registration_number}.pdf"
    encoded = quote(filename)
    headers = {
        "Content-Disposition": (f"attachment; filename=\"{filename}\"; filename*=UTF-8''{encoded}")
    }
    return Response(content=content, media_type="application/pdf", headers=headers)


@router.post("/{application_id}/submit", response_model=ApplicationRead)
def submit_application(
    application_id: uuid.UUID,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> Application:
    return application_service.submit_application(db, current_user, application_id)


@router.post("/{application_id}/withdraw", response_model=ApplicationRead)
def withdraw_application(
    application_id: uuid.UUID,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> Application:
    return application_service.withdraw_application(db, current_user, application_id)
