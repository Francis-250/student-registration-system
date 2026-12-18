import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import Campus
from app.schemas.campus import CampusCreate, CampusUpdate


def list_campuses(db: Session, *, include_inactive: bool = False) -> list[Campus]:
    query = select(Campus).order_by(Campus.name)
    if not include_inactive:
        query = query.where(Campus.is_active.is_(True))
    return list(db.scalars(query).all())


def get_campus(db: Session, campus_id: uuid.UUID) -> Campus:
    campus = db.get(Campus, campus_id)
    if campus is None:
        raise AppError(404, "campus_not_found", "Campus not found")
    return campus


def create_campus(db: Session, payload: CampusCreate) -> Campus:
    conflict = db.scalar(
        select(Campus).where((Campus.name == payload.name) | (Campus.code == payload.code))
    )
    if conflict is not None:
        if conflict.name == payload.name:
            raise AppError(409, "campus_name_taken", "Campus name is already in use")
        raise AppError(409, "campus_code_taken", "Campus code is already in use")

    campus = Campus(name=payload.name, code=payload.code, district=payload.district)
    db.add(campus)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "campus_conflict", "Campus name or code is already in use") from exc
    db.refresh(campus)
    return campus


def update_campus(db: Session, campus_id: uuid.UUID, payload: CampusUpdate) -> Campus:
    campus = get_campus(db, campus_id)
    updates = {
        key: value
        for key, value in payload.model_dump(exclude_unset=True).items()
        if value is not None
    }
    if not updates:
        return campus

    if "name" in updates and updates["name"] != campus.name:
        conflict = db.scalar(select(Campus).where(Campus.name == updates["name"]))
        if conflict is not None:
            raise AppError(409, "campus_name_taken", "Campus name is already in use")
    if "code" in updates and updates["code"] != campus.code:
        conflict = db.scalar(select(Campus).where(Campus.code == updates["code"]))
        if conflict is not None:
            raise AppError(409, "campus_code_taken", "Campus code is already in use")

    for key, value in updates.items():
        setattr(campus, key, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "campus_conflict", "Campus name or code is already in use") from exc
    db.refresh(campus)
    return campus


def deactivate_campus(db: Session, campus_id: uuid.UUID) -> Campus:
    campus = get_campus(db, campus_id)
    campus.is_active = False
    db.commit()
    db.refresh(campus)
    return campus
