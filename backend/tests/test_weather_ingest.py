from datetime import timedelta

import pytest

from app.jobs.collect_weather import build_observation

STATION = {"name": "Nairobi CBD", "latitude": -1.2921, "longitude": 36.8219}


def sample_payload() -> dict:
    return {
        "timezone": "Africa/Nairobi",
        "current": {
            "time": "2026-12-15T09:15",
            "temperature_2m": 24.5,
            "relative_humidity_2m": 61,
            "precipitation": 0.2,
            "wind_speed_10m": 11.4,
            "weather_code": 3,
        },
        "hourly": {
            "time": ["2026-12-15T08:00", "2026-12-15T09:00", "2026-12-15T10:00"],
            "visibility": [12000, 9500, 8000],
        },
    }


def test_build_observation_maps_provider_fields():
    observation = build_observation(sample_payload(), STATION)
    assert observation.temperature_c == 24.5
    assert observation.rainfall_mm == 0.2
    assert observation.humidity_percent == 61
    assert observation.wind_speed_kmh == 11.4
    assert observation.weather_code == 3
    assert observation.visibility_km == 9.5
    assert observation.latitude == -1.2921
    assert observation.longitude == 36.8219
    assert observation.data_source == "Open-Meteo"
    assert observation.observed_at.utcoffset() == timedelta(hours=3)
    assert observation.observed_at.hour == 9


def test_build_observation_requires_current_time():
    with pytest.raises(ValueError):
        build_observation({"current": {}}, STATION)


def test_visibility_is_none_when_hourly_data_is_absent():
    payload = sample_payload()
    payload["hourly"] = {}
    assert build_observation(payload, STATION).visibility_km is None
