from fastapi import APIRouter

from app.routers import (
    admin,
    applications,
    auth,
    campuses,
    documents,
    health,
    profile,
    programs,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(health.router, tags=["health"])
api_router.include_router(campuses.router, prefix="/campuses", tags=["campuses"])
api_router.include_router(programs.router, prefix="/programs", tags=["programs"])
api_router.include_router(profile.router, prefix="/profile", tags=["profile"])
api_router.include_router(documents.router, prefix="/documents", tags=["documents"])
api_router.include_router(applications.router, prefix="/applications", tags=["applications"])
api_router.include_router(admin.router, prefix="/admin", tags=["admin"])
