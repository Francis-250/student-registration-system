from fastapi import APIRouter

from app.routers import auth, campuses, health, programs

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(health.router, tags=["health"])
api_router.include_router(campuses.router, prefix="/campuses", tags=["campuses"])
api_router.include_router(programs.router, prefix="/programs", tags=["programs"])
