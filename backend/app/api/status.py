"""Live traffic provider status.

The flow provider reports what is actually configured rather than a fixed
answer: with ``TOMTOM_API_KEY`` set, observed speeds are available through
GET /traffic/flow. Routing is reported separately so this endpoint agrees with
/health and /routes/preview.
"""

from fastapi import APIRouter

from app.services.google_routes import google_routes_configured
from app.services.tomtom import tomtom_configured

router = APIRouter(tags=["status"])


@router.get("/traffic/status")
def traffic_status() -> dict[str, object]:
    google_configured = google_routes_configured()
    flow_configured = tomtom_configured()
    if flow_configured:
        message = (
            "TomTom Flow Segment Data is configured, so roads on a route are "
            "coloured from observed speeds by GET /traffic/flow. Those readings "
            "are provider observations, not TrafficMind model predictions."
        )
    else:
        message = (
            "No live traffic provider is connected: TOMTOM_API_KEY is not set, "
            "so roads stay uncoloured instead of showing congestion that was "
            "not observed."
        )
    return {
        "connected": flow_configured,
        "provider": "TomTom" if flow_configured else None,
        "routing_provider": "google" if google_configured else "osrm",
        "message": message,
    }


# Prediction model status is served by the predictions router at
# GET /predictions/status so the model metadata lives next to the prediction
# endpoints.
