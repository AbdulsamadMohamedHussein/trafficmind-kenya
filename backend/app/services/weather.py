from __future__ import annotations

import asyncio
from typing import Any

import httpx

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
CURRENT_VARIABLES = "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,weather_code"
HOURLY_VARIABLES = "precipitation_probability,precipitation"


def select_sample_indices(point_count: int, sample_count: int) -> list[int]:
    """Pick evenly spaced indices, always including the first and last point."""
    if point_count <= 0 or sample_count <= 0:
        return []
    if point_count <= sample_count:
        return list(range(point_count))
    if sample_count == 1:
        return [point_count // 2]
    step = (point_count - 1) / (sample_count - 1)
    return sorted({round(index * step) for index in range(sample_count)})


def _probability_for_current_hour(current_time: str | None, hourly: dict[str, Any]) -> float | None:
    times: list[str] = hourly.get("time") or []
    values: list[float] = hourly.get("precipitation_probability") or []
    if not current_time or not times:
        return None
    key = current_time[:13]
    for index, timestamp in enumerate(times):
        if timestamp[:13] == key and index < len(values):
            return values[index]
    return None


async def _fetch_point_weather(client: httpx.AsyncClient, longitude: float, latitude: float) -> dict[str, Any]:
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": CURRENT_VARIABLES,
        "hourly": HOURLY_VARIABLES,
        "forecast_days": 1,
        "timezone": "auto",
    }
    response = await client.get(OPEN_METEO_URL, params=params)
    response.raise_for_status()
    data = response.json()
    current = data.get("current") or {}
    return {
        "latitude": latitude,
        "longitude": longitude,
        "timezone": data.get("timezone"),
        "current": current,
        "precipitation_probability": _probability_for_current_hour(current.get("time"), data.get("hourly") or {}),
    }


def _summarize(samples: list[dict[str, Any]]) -> dict[str, Any]:
    temperatures = [item["current"]["temperature_2m"] for item in samples if item["current"].get("temperature_2m") is not None]
    rainfall = [item["current"]["precipitation"] for item in samples if item["current"].get("precipitation") is not None]
    wind = [item["current"]["wind_speed_10m"] for item in samples if item["current"].get("wind_speed_10m") is not None]
    humidity = [item["current"]["relative_humidity_2m"] for item in samples if item["current"].get("relative_humidity_2m") is not None]
    probabilities = [item["precipitation_probability"] for item in samples if item.get("precipitation_probability") is not None]
    weather_codes = [item["current"]["weather_code"] for item in samples if item["current"].get("weather_code") is not None]
    return {
        "temperature_c_min": min(temperatures) if temperatures else None,
        "temperature_c_max": max(temperatures) if temperatures else None,
        "temperature_c_avg": round(sum(temperatures) / len(temperatures), 1) if temperatures else None,
        "precipitation_mm_max": max(rainfall) if rainfall else None,
        "wind_speed_kmh_max": max(wind) if wind else None,
        "humidity_percent_max": max(humidity) if humidity else None,
        "precipitation_probability_max": max(probabilities) if probabilities else None,
        "worst_weather_code": max(weather_codes) if weather_codes else None,
    }


async def collect_route_weather(coordinates: list[list[float]], sample_count: int = 3) -> dict[str, Any]:
    """Sample Open-Meteo at evenly spaced positions along a GeoJSON LineString."""
    indices = select_sample_indices(len(coordinates), sample_count)
    async with httpx.AsyncClient(timeout=15) as client:
        samples = await asyncio.gather(
            *(_fetch_point_weather(client, coordinates[index][0], coordinates[index][1]) for index in indices)
        )
    for position, sample in enumerate(samples):
        if position == 0:
            sample["role"] = "Origin"
        elif position == len(samples) - 1:
            sample["role"] = "Destination"
        else:
            sample["role"] = f"Along route {position}"
    return {
        "source": "Open-Meteo",
        "sample_count": len(samples),
        "samples": samples,
        "summary": _summarize(samples),
    }
