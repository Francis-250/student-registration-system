import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.models import Document, DocumentType, User
from app.services.profiles import has_pending_application

ALLOWED_CONTENT_TYPES = ("application/pdf", "image/jpeg", "image/png")


def detect_content_type(data: bytes) -> str | None:
    """Detect the real content type from file signatures, ignoring client headers."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return None


def sanitize_filename(filename: str | None) -> str:
    base = Path(filename or "document").name
    cleaned = "".join(
        character for character in base if character.isprintable() and character not in '\r\n"\\'
    ).strip()
    return (cleaned or "document")[:255]


def ensure_documents_unlocked(db: Session, student: User) -> None:
    if has_pending_application(db, student.id):
        raise AppError(
            409,
            "documents_locked",
            "Documents are locked until the pending application receives a decision",
        )


def list_documents(db: Session, student_id: uuid.UUID) -> list[Document]:
    return list(
        db.scalars(
            select(Document)
            .where(Document.student_id == student_id)
            .order_by(Document.created_at, Document.type)
        ).all()
    )


def get_document(db: Session, document_id: uuid.UUID) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise AppError(404, "document_not_found", "Document not found")
    return document


def upload_document(
    db: Session,
    student: User,
    document_type: DocumentType,
    file_name: str | None,
    data: bytes,
) -> Document:
    ensure_documents_unlocked(db, student)

    if not data:
        raise AppError(422, "empty_file", "Uploaded file is empty")
    if len(data) > settings.max_document_size_bytes:
        raise AppError(
            413,
            "file_too_large",
            f"Document must be at most {settings.max_document_size_bytes} bytes",
        )

    content_type = detect_content_type(data)
    if content_type is None or content_type not in ALLOWED_CONTENT_TYPES:
        raise AppError(
            422,
            "invalid_file_type",
            "Only PDF, JPG or PNG files are accepted",
        )

    existing = db.scalar(
        select(Document.id).where(
            Document.student_id == student.id,
            Document.type == document_type,
        )
    )
    if existing is not None:
        raise AppError(
            409,
            "document_type_already_uploaded",
            "A document of this type has already been uploaded",
        )

    document = Document(
        student_id=student.id,
        type=document_type,
        file_name=sanitize_filename(file_name),
        content_type=content_type,
        size=len(data),
        data=data,
    )
    db.add(document)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            409,
            "document_type_already_uploaded",
            "A document of this type has already been uploaded",
        ) from exc
    db.refresh(document)
    return document


def delete_document(db: Session, student: User, document_id: uuid.UUID) -> None:
    document = get_document(db, document_id)
    if document.student_id != student.id:
        raise AppError(403, "forbidden", "You do not have permission to delete this document")
    ensure_documents_unlocked(db, student)
    db.delete(document)
    db.commit()
