import pytest

from app.api.environment import aqi_band, parse_air_quality, parse_daylight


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
