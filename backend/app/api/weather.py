from __future__ import annotations

import httpx
from fastapi import APIRouter, HTTPException, Query

from app.services.weather import collect_route_weather
from app.schemas import RouteWeatherRequest

router = APIRouter(tags=["weather"])


@router.get("/weather")
async def get_weather(
    latitude: float = Query(-1.2921, ge=-90, le=90),
    longitude: float = Query(36.8219, ge=-180, le=180),
) -> dict[str, object]:
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,weather_code",
        "hourly": "precipitation_probability,precipitation,visibility,wind_speed_10m",
        "forecast_days": 1,
        "timezone": "auto",
    }
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get("https://api.open-meteo.com/v1/forecast", params=params)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Weather provider error: {exc}") from exc
    return {
        "source": "Open-Meteo",
        "latitude": latitude,
        "longitude": longitude,
        "timezone": data.get("timezone"),
        "current": data.get("current"),
        "hourly": data.get("hourly"),
    }


@router.post("/weather/route")
async def get_route_weather(request: RouteWeatherRequest) -> dict[str, object]:
    for point in request.coordinates:
        if len(point) != 2:
            raise HTTPException(status_code=422, detail="Each coordinate must be a [longitude, latitude] pair.")
        longitude, latitude = point
        if not -180 <= longitude <= 180 or not -90 <= latitude <= 90:
            raise HTTPException(status_code=422, detail="Coordinates must be [longitude, latitude] within valid ranges.")
    try:
        return await collect_route_weather(request.coordinates, request.samples)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Weather provider error: {exc}") from exc
