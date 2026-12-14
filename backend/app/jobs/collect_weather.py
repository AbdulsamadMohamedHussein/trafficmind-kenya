"""Collect current weather for Kenyan monitoring points and store real observations.

Run from the backend folder:
    .\\.venv\\Scripts\\python.exe -m app.jobs.collect_weather
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import select

from app.database import SessionLocal
from app.models import WeatherObservation

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
CURRENT_FIELDS = "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,weather_code"
# Kenya has no daylight saving time, so East Africa Time is a fixed UTC+3 offset.
EAST_AFRICA_TIME = timezone(timedelta(hours=3))

STATIONS = [
    {"name": "Nairobi CBD", "latitude": -1.2921, "longitude": 36.8219},
    {"name": "Mombasa Road", "latitude": -1.3320, "longitude": 36.8830},
    {"name": "Thika Road", "latitude": -1.2180, "longitude": 36.8850},
    {"name": "JKIA", "latitude": -1.3192, "longitude": 36.9278},
    {"name": "Nakuru", "latitude": -0.3031, "longitude": 36.0800},
    {"name": "Mombasa Island", "latitude": -4.0435, "longitude": 39.6682},
    {"name": "Kisumu", "latitude": -0.0917, "longitude": 34.7680},
    {"name": "Eldoret", "latitude": 0.5143, "longitude": 35.2698},
]


def _current_hour_visibility(payload: dict[str, Any], current_time: str) -> float | None:
    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []
    values = hourly.get("visibility") or []
    hour_prefix = current_time[:13]
    for index, timestamp in enumerate(times):
        if str(timestamp).startswith(hour_prefix) and index < len(values):
            meters = values[index]
            return round(meters / 1000.0, 2) if meters is not None else None
    return None


def build_observation(payload: dict[str, Any], station: dict[str, Any]) -> WeatherObservation:
    """Map an Open-Meteo response to a WeatherObservation without inventing values."""
    current = payload.get("current") or {}
    if not current.get("time"):
        raise ValueError("Open-Meteo payload has no current time.")

    observed_at = datetime.fromisoformat(current["time"])
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=EAST_AFRICA_TIME)

    return WeatherObservation(
        observed_at=observed_at,
        latitude=float(station["latitude"]),
        longitude=float(station["longitude"]),
        temperature_c=current.get("temperature_2m"),
        rainfall_mm=current.get("precipitation"),
        humidity_percent=current.get("relative_humidity_2m"),
        wind_speed_kmh=current.get("wind_speed_10m"),
        visibility_km=_current_hour_visibility(payload, current["time"]),
        weather_code=current.get("weather_code"),
        data_source="Open-Meteo",
    )


async def fetch_station(client: httpx.AsyncClient, station: dict[str, Any]) -> dict[str, Any]:
    params = {
        "latitude": station["latitude"],
        "longitude": station["longitude"],
        "current": CURRENT_FIELDS,
        "hourly": "visibility",
        "forecast_days": 1,
        "timezone": "auto",
    }
    response = await client.get(OPEN_METEO_URL, params=params)
    response.raise_for_status()
    return response.json()


async def collect(stations: list[dict[str, Any]], dry_run: bool = False) -> tuple[int, int, list[tuple[str, str]]]:
    stored = 0
    skipped = 0
    failures: list[tuple[str, str]] = []

    async with httpx.AsyncClient(timeout=25) as client:
        for station in stations:
            try:
                payload = await fetch_station(client, station)
                observation = build_observation(payload, station)
            except Exception as exc:  # network or payload problem for this station only
                failures.append((station["name"], str(exc)))
                continue

            if dry_run:
                print(
                    f"{station['name']}: {observation.temperature_c} C, "
                    f"rain {observation.rainfall_mm} mm at {observation.observed_at.isoformat()}"
                )
                continue

            session = SessionLocal()
            try:
                exists = session.scalar(
                    select(WeatherObservation.id).where(
                        WeatherObservation.observed_at == observation.observed_at,
                        WeatherObservation.latitude == observation.latitude,
                        WeatherObservation.longitude == observation.longitude,
                    )
                )
                if exists:
                    skipped += 1
                else:
                    session.add(observation)
                    session.commit()
                    stored += 1
            finally:
                session.close()

    return stored, skipped, failures


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect real weather observations for Kenya.")
    parser.add_argument("--limit", type=int, default=len(STATIONS), help="How many stations to collect")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and print without writing to the database")
    args = parser.parse_args()

    stations = STATIONS[: max(1, args.limit)]
    stored, skipped, failures = asyncio.run(collect(stations, args.dry_run))
    print(f"stored={stored} skipped={skipped} failed={len(failures)}")
    for name, reason in failures:
        print(f"  {name}: {reason}")


if __name__ == "__main__":
    main()
