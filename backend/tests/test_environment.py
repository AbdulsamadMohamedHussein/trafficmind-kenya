from datetime import datetime, timezone

import pytest

from app.api.environment import (
    aqi_band,
    east_africa_hour_stamp,
    parse_air_quality,
    parse_daylight,
    parse_hourly_rain,
    upcoming_hours,
)


def test_aqi_bands_match_the_us_thresholds():
    assert aqi_band(None) == "unknown"
    assert aqi_band(25) == "good"
    assert aqi_band(50) == "good"
    assert aqi_band(51) == "moderate"
    assert aqi_band(100) == "moderate"
    assert aqi_band(120) == "unhealthy-sensitive"
    assert aqi_band(180) == "unhealthy"
    assert aqi_band(250) == "very-unhealthy"
    assert aqi_band(320) == "hazardous"


def test_parse_air_quality_maps_fields_and_band():
    payload = {
        "current": {
            "time": "2026-12-19T09:00",
            "us_aqi": 62,
            "pm2_5": 21.4,
            "pm10": 38.0,
            "carbon_monoxide": 240.0,
            "nitrogen_dioxide": 18.2,
            "ozone": 55.0,
        }
    }
    reading = parse_air_quality(payload)
    assert reading["observed_at"] == "2026-12-19T09:00"
    assert reading["us_aqi"] == 62
    assert reading["band"] == "moderate"
    assert reading["pm2_5"] == 21.4


def test_parse_air_quality_requires_a_time():
    with pytest.raises(ValueError):
        parse_air_quality({"current": {}})


def test_parse_daylight_reads_the_first_day():
    payload = {
        "daily": {
            "time": ["2026-12-19"],
            "sunrise": ["2026-12-19T06:24"],
            "sunset": ["2026-12-19T18:41"],
        }
    }
    times = parse_daylight(payload)
    assert times["sunrise"] == "2026-12-19T06:24"
    assert times["sunset"] == "2026-12-19T18:41"


def test_parse_daylight_requires_sunrise_and_sunset():
    with pytest.raises(ValueError):
        parse_daylight({"daily": {"time": ["2026-12-19"], "sunrise": [], "sunset": []}})


def test_parse_hourly_rain_keeps_provider_values():
    payload = {
        "hourly": {
            "time": ["2026-12-19T15:00", "2026-12-19T16:00"],
            "precipitation_probability": [40, 65],
            "precipitation": [0.1, 1.4],
            "temperature_2m": [25.4, 24.1],
        }
    }
    entries = parse_hourly_rain(payload, 12)
    assert entries[0] == {
        "time": "2026-12-19T15:00",
        "probability": 40,
        "precipitation_mm": 0.1,
        "temperature_c": 25.4,
    }
    assert entries[1]["probability"] == 65
    assert entries[1]["temperature_c"] == 24.1


def test_parse_hourly_rain_limits_to_requested_hours():
    payload = {
        "hourly": {
            "time": [f"2026-12-19T{hour:02d}:00" for hour in range(12)],
            "precipitation_probability": list(range(12)),
            "precipitation": [0] * 12,
        }
    }
    assert len(parse_hourly_rain(payload, 6)) == 6


def test_parse_hourly_rain_requires_entries():
    with pytest.raises(ValueError):
        parse_hourly_rain({"hourly": {"time": []}}, 6)


def test_upcoming_hours_drops_the_past():
    entries = [
        {"time": "2026-12-19T08:00", "probability": 10},
        {"time": "2026-12-19T09:00", "probability": 20},
        {"time": "2026-12-19T10:00", "probability": 30},
    ]
    upcoming = upcoming_hours(entries, "2026-12-19T09:00", 6)
    assert [entry["time"] for entry in upcoming] == ["2026-12-19T09:00", "2026-12-19T10:00"]


def test_east_africa_hour_stamp_is_utc_plus_three():
    moment = datetime(2026, 12, 19, 21, 30, tzinfo=timezone.utc)
    assert east_africa_hour_stamp(moment) == "2026-12-20T00:00"
