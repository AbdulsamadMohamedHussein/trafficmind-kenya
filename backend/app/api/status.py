from fastapi import APIRouter

router = APIRouter(tags=["status"])


@router.get("/traffic/status")
def traffic_status() -> dict[str, object]:
    return {
        "connected": False,
        "provider": None,
        "message": "Connect a supported live traffic provider before displaying live congestion.",
    }


# Prediction model status is served by the predictions router at
# GET /predictions/status so the model metadata lives next to the prediction
# endpoints.
