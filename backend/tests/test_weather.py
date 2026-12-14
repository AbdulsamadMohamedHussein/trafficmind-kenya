from app.services.weather import _probability_for_current_hour, select_sample_indices


def test_sample_indices_include_endpoints():
    indices = select_sample_indices(473, 3)
    assert indices[0] == 0
    assert indices[-1] == 472
    assert len(indices) == 3


def test_sample_indices_cap_to_available_points():
    assert select_sample_indices(3, 5) == [0, 1, 2]


def test_sample_indices_empty_route():
    assert select_sample_indices(0, 3) == []


def test_probability_matches_current_hour():
    hourly = {
        "time": ["2026-12-14T16:00", "2026-12-14T17:00"],
        "precipitation_probability": [10, 20],
    }
    assert _probability_for_current_hour("2026-12-14T17:15", hourly) == 20


def test_probability_missing_hour_returns_none():
    hourly = {"time": ["2026-12-14T16:00"], "precipitation_probability": [10]}
    assert _probability_for_current_hour("2026-12-15T09:00", hourly) is None
