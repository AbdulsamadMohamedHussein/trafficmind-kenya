from fastapi import APIRouter

from app.api import assistant, environment, health, journeys, landmarks, places, predictions, status, traffic, weather

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(weather.router)
api_router.include_router(environment.router)
api_router.include_router(places.router)
api_router.include_router(landmarks.router)
api_router.include_router(journeys.router)
api_router.include_router(traffic.router)
api_router.include_router(predictions.router)
api_router.include_router(assistant.router)
api_router.include_router(status.router)
