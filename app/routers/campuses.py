import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.security import require_admin
from app.db.session import get_db
from app.models import Campus, User
from app.schemas.campus import CampusCreate, CampusRead, CampusUpdate
from app.services import campuses as campus_service

router = APIRouter()


@router.get("", response_model=list[CampusRead])
def list_campuses(db: Session = Depends(get_db)) -> list[Campus]:
    return campus_service.list_campuses(db)


@router.get("/{campus_id}", response_model=CampusRead)
def get_campus(campus_id: uuid.UUID, db: Session = Depends(get_db)) -> Campus:
    return campus_service.get_campus(db, campus_id)


@router.post("", response_model=CampusRead, status_code=status.HTTP_201_CREATED)
def create_campus(
    payload: CampusCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Campus:
    return campus_service.create_campus(db, payload)


@router.patch("/{campus_id}", response_model=CampusRead)
def update_campus(
    campus_id: uuid.UUID,
    payload: CampusUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Campus:
    return campus_service.update_campus(db, campus_id, payload)


@router.post("/{campus_id}/deactivate", response_model=CampusRead)
def deactivate_campus(
    campus_id: uuid.UUID,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Campus:
    return campus_service.deactivate_campus(db, campus_id)
