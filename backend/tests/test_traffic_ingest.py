from datetime import datetime, timezone

import pytest

from app.jobs.collect_traffic_flow import DATA_SOURCE, build_observation, redact

OBSERVED = datetime(2026, 12, 19, 8, 30, tzinfo=timezone.utc)


def reading(**overrides):
    base = {
        "current_speed_kmh": 24.0,
        "free_flow_speed_kmh": 71.0,
        "congestion": "heavy",
        "road_closure": False,
        "confidence": 0.8,
    }
    base.update(overrides)
    return base


def test_build_observation_maps_provider_fields():
    observation = build_observation(7, reading(), OBSERVED)
    assert observation.road_segment_id == 7
    assert observation.average_speed_kmh == 24.0
    assert observation.congestion_level == "heavy"
    assert observation.observed_at == OBSERVED
    assert observation.data_source == DATA_SOURCE


def test_unknown_fields_stay_null():
    observation = build_observation(7, reading(), OBSERVED)
    # TomTom flow gives no vehicle count or occupancy, so neither is guessed.
    assert observation.vehicle_count is None
    assert observation.occupancy is None
    assert observation.quality_flag is None


def test_closure_is_flagged():
    observation = build_observation(9, reading(road_closure=True), OBSERVED)
    assert observation.quality_flag == "road_closure"


def test_reading_without_speed_is_rejected():
    with pytest.raises(ValueError):
        build_observation(1, reading(current_speed_kmh=None), OBSERVED)


def test_reading_without_congestion_is_rejected():
    with pytest.raises(ValueError):
        build_observation(1, reading(congestion=None), OBSERVED)


def test_provider_errors_do_not_print_the_api_key():
    message = (
        "Client error '400 Bad Request' for url "
        "'https://api.tomtom.com/traffic/services/4/flowSegmentData?key=SECRET123&unit=KMPH'"
    )
    cleaned = redact(message)
    assert "SECRET123" not in cleaned
    assert "key=***" in cleaned
