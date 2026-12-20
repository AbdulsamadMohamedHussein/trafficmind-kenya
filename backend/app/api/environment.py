"""Environmental context for a place: air quality and daylight.

Both come from Open-Meteo, which is key-free. Nothing here is measured by
TrafficMind, and the responses say what the number actually is: modelled CAMS
air quality and a computed sunrise/sunset, never a roadside sensor.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query

router = APIRouter(tags=["environment"])

AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_FIELDS = "pm2_5,pm10,carbon_monoxide,nitrogen_dioxide,ozone,us_aqi"
EAST_AFRICA_TIME_ZONE = "Africa/Nairobi"


def aqi_band(value: float | None) -> str:
    """US AQI bands, so the label matches the number that is shown."""
    if value is None:
        return "unknown"
    if value <= 50:
        return "good"
    if value <= 100:
        return "moderate"
    if value <= 150:
        return "unhealthy-sensitive"
    if value <= 200:
        return "unhealthy"
    if value <= 300:
        return "very-unhealthy"
    return "hazardous"


def parse_air_quality(payload: dict[str, Any]) -> dict[str, Any]:
    current = payload.get("current") or {}
    if not current.get("time"):
        raise ValueError("The air-quality response has no current reading.")
    aqi = current.get("us_aqi")
    return {
        "observed_at": current["time"],
        "us_aqi": aqi,
        "band": aqi_band(aqi),
        "pm2_5": current.get("pm2_5"),
        "pm10": current.get("pm10"),
        "carbon_monoxide": current.get("carbon_monoxide"),
        "nitrogen_dioxide": current.get("nitrogen_dioxide"),
        "ozone": current.get("ozone"),
    }


def parse_daylight(payload: dict[str, Any]) -> dict[str, Any]:
    daily = payload.get("daily") or {}
    sunrise = (daily.get("sunrise") or [None])[0]
    sunset = (daily.get("sunset") or [None])[0]
    if not sunrise or not sunset:
        raise ValueError("The daylight response has no sunrise or sunset.")
    return {
        "date": (daily.get("time") or [None])[0],
        "sunrise": sunrise,
        "sunset": sunset,
    }


def parse_hourly_rain(payload: dict[str, Any], hours: int = 12) -> list[dict[str, Any]]:
    """Hourly forecast entries, keeping the provider's own values."""
    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []
    probabilities = hourly.get("precipitation_probability") or []
    amounts = hourly.get("precipitation") or []
    temperatures = hourly.get("temperature_2m") or []
    entries: list[dict[str, Any]] = []
    for index, timestamp in enumerate(times[:hours]):
        entries.append(
            {
                "time": timestamp,
                "probability": probabilities[index] if index < len(probabilities) else None,
                "precipitation_mm": amounts[index] if index < len(amounts) else None,
                "temperature_c": temperatures[index] if index < len(temperatures) else None,
            }
        )
    if not entries:
        raise ValueError("The forecast response has no hourly entries.")
    return entries


def upcoming_hours(entries: list[dict[str, Any]], current_stamp: str, hours: int) -> list[dict[str, Any]]:
    """Drop hours that have already passed, so the strip starts at the next one."""
    return [entry for entry in entries if entry["time"] >= current_stamp][:hours]


def east_africa_hour_stamp(moment: datetime | None = None) -> str:
    """Current hour in East Africa Time as 2026-12-19T15, matching Open-Meteo stamps."""
    offset_now = (moment or datetime.now(timezone.utc)) + timedelta(hours=3)
    return offset_now.strftime("%Y-%m-%dT%H:00")


async def _fetch(url: str, params: dict[str, Any], label: str) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            return response.json()
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"{label} is unavailable right now: {exc}",
        ) from exc


@router.get("/environment/air-quality")
async def air_quality(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
) -> dict[str, Any]:
    payload = await _fetch(
        AIR_QUALITY_URL,
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": AIR_FIELDS,
            "timezone": EAST_AFRICA_TIME_ZONE,
        },
        "Air quality",
    )
    try:
        reading = parse_air_quality(payload)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {
        **reading,
        "source": "Open-Meteo Air Quality (CAMS)",
        "note": (
            "Modelled CAMS air quality for this location, not a roadside sensor. "
            "Use it as context for exposure, not as a measurement of the street."
        ),
    }


@router.get("/environment/daylight")
async def daylight(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
) -> dict[str, Any]:
    payload = await _fetch(
        FORECAST_URL,
        {
            "latitude": latitude,
            "longitude": longitude,
            "daily": "sunrise,sunset",
            "forecast_days": 1,
            "timezone": EAST_AFRICA_TIME_ZONE,
        },
        "Daylight times",
    )
    try:
        times = parse_daylight(payload)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {
        **times,
        "source": "Open-Meteo",
        "note": "Sunrise and sunset are computed for this location in East Africa Time.",
    }


@router.get("/environment/rain-outlook")
async def rain_outlook(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    hours: int = Query(12, ge=1, le=24),
) -> dict[str, Any]:
    payload = await _fetch(
        FORECAST_URL,
        {
            "latitude": latitude,
            "longitude": longitude,
            "hourly": "precipitation_probability,precipitation,temperature_2m",
            "forecast_days": 2,
            "timezone": EAST_AFRICA_TIME_ZONE,
        },
        "Rain outlook",
    )
    try:
        entries = parse_hourly_rain(payload, 24)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    hours_ahead = upcoming_hours(entries, east_africa_hour_stamp(), hours)
    if not hours_ahead:
        raise HTTPException(status_code=502, detail="The forecast has no upcoming hours.")
    return {
        "hours": hours_ahead,
        "source": "Open-Meteo",
        "note": (
            "Hourly rain forecast for this location, starting with the current hour. "
            "Probability is a forecast, not a radar observation of the street."
        ),
    }
