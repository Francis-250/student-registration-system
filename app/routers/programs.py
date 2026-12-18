import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security import require_admin
from app.db.session import get_db
from app.models import Program, User
from app.schemas.program import (
    ProgramCreate,
    ProgramCriteriaSet,
    ProgramRead,
    ProgramUpdate,
)
from app.services import programs as program_service

router = APIRouter()


@router.get("", response_model=list[ProgramRead])
def list_programs(
    campus_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[Program]:
    return program_service.list_programs(db, campus_id=campus_id)


@router.get("/{program_id}", response_model=ProgramRead)
def get_program(program_id: uuid.UUID, db: Session = Depends(get_db)) -> Program:
    return program_service.get_program(db, program_id)


@router.post("", response_model=ProgramRead, status_code=status.HTTP_201_CREATED)
def create_program(
    payload: ProgramCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Program:
    return program_service.create_program(db, payload)


@router.patch("/{program_id}", response_model=ProgramRead)
def update_program(
    program_id: uuid.UUID,
    payload: ProgramUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Program:
    return program_service.update_program(db, program_id, payload)


@router.post("/{program_id}/deactivate", response_model=ProgramRead)
def deactivate_program(
    program_id: uuid.UUID,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Program:
    return program_service.deactivate_program(db, program_id)


@router.put("/{program_id}/criteria", response_model=ProgramRead)
def set_program_criteria(
    program_id: uuid.UUID,
    payload: ProgramCriteriaSet,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Program:
    return program_service.set_program_criteria(db, program_id, payload)
