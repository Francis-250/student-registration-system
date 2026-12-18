import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.models import Campus, Program, ProgramCriteria
from app.schemas.program import ProgramCreate, ProgramCriteriaSet, ProgramUpdate


def _program_query():
    return select(Program).options(
        selectinload(Program.campus),
        selectinload(Program.criteria),
    )


def list_programs(db: Session, *, campus_id: uuid.UUID | None = None) -> list[Program]:
    query = (
        _program_query()
        .join(Campus, Program.campus_id == Campus.id)
        .where(Program.is_active.is_(True), Campus.is_active.is_(True))
        .order_by(Program.name)
    )
    if campus_id is not None:
        query = query.where(Program.campus_id == campus_id)
    return list(db.scalars(query).all())


def get_program(db: Session, program_id: uuid.UUID) -> Program:
    program = db.scalar(_program_query().where(Program.id == program_id))
    if program is None:
        raise AppError(404, "program_not_found", "Program not found")
    return program


def create_program(db: Session, payload: ProgramCreate) -> Program:
    campus = db.get(Campus, payload.campus_id)
    if campus is None:
        raise AppError(404, "campus_not_found", "Campus not found")
    if not campus.is_active:
        raise AppError(409, "campus_inactive", "Cannot create a program under an inactive campus")

    conflict = db.scalar(select(Program).where(Program.code == payload.code))
    if conflict is not None:
        raise AppError(409, "program_code_taken", "Program code is already in use")

    program = Program(
        campus_id=payload.campus_id,
        name=payload.name,
        code=payload.code,
        capacity=payload.capacity,
        application_opens_at=payload.application_opens_at,
        application_closes_at=payload.application_closes_at,
    )
    db.add(program)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "program_conflict", "Program code is already in use") from exc
    return get_program(db, program.id)


def update_program(db: Session, program_id: uuid.UUID, payload: ProgramUpdate) -> Program:
    program = get_program(db, program_id)
    updates = {
        key: value
        for key, value in payload.model_dump(exclude_unset=True).items()
        if value is not None
    }
    if not updates:
        return program

    if "campus_id" in updates and updates["campus_id"] != program.campus_id:
        campus = db.get(Campus, updates["campus_id"])
        if campus is None:
            raise AppError(404, "campus_not_found", "Campus not found")
        if not campus.is_active:
            raise AppError(409, "campus_inactive", "Cannot move a program to an inactive campus")

    if "code" in updates and updates["code"] != program.code:
        conflict = db.scalar(select(Program).where(Program.code == updates["code"]))
        if conflict is not None:
            raise AppError(409, "program_code_taken", "Program code is already in use")

    opens_at = updates.get("application_opens_at", program.application_opens_at)
    closes_at = updates.get("application_closes_at", program.application_closes_at)
    if closes_at <= opens_at:
        raise AppError(
            422,
            "invalid_application_window",
            "application_closes_at must be after application_opens_at",
        )

    for key, value in updates.items():
        setattr(program, key, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "program_conflict", "Program code is already in use") from exc
    return get_program(db, program.id)


def deactivate_program(db: Session, program_id: uuid.UUID) -> Program:
    program = get_program(db, program_id)
    program.is_active = False
    db.commit()
    return get_program(db, program.id)


def set_program_criteria(
    db: Session, program_id: uuid.UUID, payload: ProgramCriteriaSet
) -> Program:
    program = get_program(db, program_id)
    criteria = program.criteria
    values = {
        "min_average_score": payload.min_average_score,
        "min_age": payload.min_age,
        "max_age": payload.max_age,
        "allowed_combinations": payload.allowed_combinations,
        "earliest_completion_year": payload.earliest_completion_year,
        "required_documents": [document.value for document in payload.required_documents],
    }

    if criteria is None:
        program.criteria = ProgramCriteria(**values)
    else:
        for key, value in values.items():
            setattr(criteria, key, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "criteria_conflict", "Program criteria could not be saved") from exc
    db.expire(program, ["criteria"])
    return get_program(db, program.id)
