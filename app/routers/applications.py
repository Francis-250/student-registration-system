import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.security import require_student
from app.db.session import get_db
from app.models import Application, User
from app.schemas.application import ApplicationCreate, ApplicationRead
from app.services import applications as application_service

router = APIRouter()


@router.post("", response_model=ApplicationRead, status_code=status.HTTP_201_CREATED)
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
