"""Live traffic provider status.

No continuous Kenyan traffic feed is connected, so ``connected`` is always
false. The routing provider that *is* configured is reported separately, so
this endpoint agrees with /health and /routes/preview instead of claiming no
provider exists at all.
"""

from fastapi import APIRouter

from app.services.google_routes import google_routes_configured

router = APIRouter(tags=["status"])


@router.get("/traffic/status")
def traffic_status() -> dict[str, object]:
    google_configured = google_routes_configured()
    if google_configured:
        message = (
            "No live Kenyan traffic feed is connected. Google Routes API is "
            "configured, so route previews use traffic-aware provider estimates, "
            "not TrafficMind model predictions."
        )
    else:
        message = (
            "No live Kenyan traffic feed is connected and GOOGLE_MAPS_API_KEY is "
            "not set, so route previews use OSRM estimates without traffic."
        )
    return {
        "connected": False,
        "provider": None,
        "routing_provider": "google" if google_configured else "osrm",
        "message": message,
    }


# Prediction model status is served by the predictions router at
# GET /predictions/status so the model metadata lives next to the prediction
# endpoints.
