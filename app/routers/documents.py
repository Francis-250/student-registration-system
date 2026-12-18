import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.core.security import get_current_user, require_student
from app.db.session import get_db
from app.models import Document, DocumentType, User, UserRole
from app.schemas.document import DocumentRead
from app.services import documents as document_service

router = APIRouter()


@router.post("", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
async def upload_document(
    document_type: DocumentType = Form(alias="type"),
    file: UploadFile = File(...),
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> Document:
    data = await file.read(settings.max_document_size_bytes + 1)
    return document_service.upload_document(
        db,
        current_user,
        document_type,
        file.filename,
        data,
    )


@router.get("", response_model=list[DocumentRead])
def list_documents(
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> list[Document]:
    return document_service.list_documents(db, current_user.id)


@router.get("/{document_id}/download")
def download_document(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    document = document_service.get_document(db, document_id)
    if current_user.role == UserRole.STUDENT and document.student_id != current_user.id:
        raise AppError(
            403,
            "forbidden",
            "You do not have permission to download this document",
        )

    safe_name = document.file_name.replace('"', "")
    encoded_name = quote(safe_name)
    headers = {
        "Content-Disposition": (
            f"attachment; filename=\"{safe_name}\"; filename*=UTF-8''{encoded_name}"
        )
    }
    return Response(
        content=document.data,
        media_type=document.content_type,
        headers=headers,
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> Response:
    document_service.delete_document(db, current_user, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
