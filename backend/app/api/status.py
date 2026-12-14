from fastapi import APIRouter

router = APIRouter(tags=["status"])


@router.get("/traffic/status")
def traffic_status() -> dict[str, object]:
    return {
        "connected": False,
        "provider": None,
        "message": "Connect a supported live traffic provider before displaying live congestion.",
    }


@router.get("/predictions/status")
def prediction_status() -> dict[str, object]:
    return {
        "model_loaded": False,
        "model": None,
        "message": "Traffic prediction model has not been trained yet.",
    }
