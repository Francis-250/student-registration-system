from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_db

router = APIRouter()


def check_health(db: Session) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise AppError(503, "database_unavailable", "Database connection failed") from exc
    return {"status": "ok", "database": "ok"}


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, str]:
    return check_health(db)
