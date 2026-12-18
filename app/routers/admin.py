import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security import require_admin, require_super_admin
from app.db.session import get_db
from app.models import ApplicationStatus, User
from app.schemas.admin import (
    AdminApplicationDetail,
    AdminApplicationList,
    AdminApplicationRead,
    AdminCreate,
    ApproveRequest,
    RejectRequest,
    SetupTokenResponse,
    StatisticsResponse,
)
from app.schemas.auth import UserResponse
from app.services import admins as admin_service
from app.services import review as review_service

router = APIRouter()


@router.get("/applications", response_model=AdminApplicationList)
def list_applications(
    status_filter: ApplicationStatus | None = Query(default=None, alias="status"),
    program_id: uuid.UUID | None = Query(default=None),
    campus_id: uuid.UUID | None = Query(default=None),
    academic_year: str | None = Query(default=None),
    eligible: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminApplicationList:
    items, total = review_service.list_applications(
        db,
        status=status_filter,
        program_id=program_id,
        campus_id=campus_id,
        academic_year=academic_year,
        eligible=eligible,
        search=search,
        page=page,
        page_size=page_size,
    )
    pages = (total + page_size - 1) // page_size
    return AdminApplicationList(
        items=[AdminApplicationRead.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


@router.get("/applications/{application_id}", response_model=AdminApplicationDetail)
def get_application_detail(
    application_id: uuid.UUID,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminApplicationDetail:
    return review_service.get_application_detail(db, application_id)


@router.post(
    "/applications/{application_id}/start-review",
    response_model=AdminApplicationRead,
)
def start_review(
    application_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminApplicationRead:
    return review_service.start_review(db, current_user, application_id)


@router.post("/applications/{application_id}/approve", response_model=AdminApplicationRead)
def approve_application(
    application_id: uuid.UUID,
    payload: ApproveRequest | None = None,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminApplicationRead:
    return review_service.approve_application(
        db, current_user, application_id, payload or ApproveRequest()
    )


@router.post("/applications/{application_id}/reject", response_model=AdminApplicationRead)
def reject_application(
    application_id: uuid.UUID,
    payload: RejectRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminApplicationRead:
    return review_service.reject_application(db, current_user, application_id, payload)


@router.post(
    "/students/{student_id}/setup-token",
    response_model=SetupTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def issue_setup_token(
    student_id: uuid.UUID,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SetupTokenResponse:
    student, raw_token, expires_at = admin_service.issue_setup_token_for_student(db, student_id)
    return SetupTokenResponse(
        user_id=student.id,
        registration_number=student.registration_number or "",
        setup_token=raw_token,
        setup_token_expires_at=expires_at,
    )


@router.get("/statistics", response_model=StatisticsResponse)
def get_statistics(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> StatisticsResponse:
    return review_service.get_statistics(db)


@router.post("/admins", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_admin(
    payload: AdminCreate,
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> User:
    return admin_service.create_admin(db, payload)


@router.get("/admins", response_model=list[UserResponse])
def list_admins(
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> list[User]:
    return admin_service.list_admins(db)


@router.post("/admins/{admin_id}/deactivate", response_model=UserResponse)
def deactivate_admin(
    admin_id: uuid.UUID,
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> User:
    return admin_service.deactivate_admin(db, admin_id)
