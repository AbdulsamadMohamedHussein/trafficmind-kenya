from fastapi import APIRouter

from app.services.google_routes import google_routes_configured

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "healthy",
        "project": "TrafficMind AI Kenya",
        "version": "0.1.0",
        "google_routes_configured": google_routes_configured(),
    }
