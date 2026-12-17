"""Tests for ingesting published traffic counts.

These check the provenance rules, not the database: a count that cannot be
attributed, or that lands on a road the dataset does not know, must be refused
rather than stored somewhere plausible.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.jobs.ingest_traffic_counts import (
    CountRow,
    CountRowError,
    match_rows,
    normalise_road_name,
    parse_count_row,
    parse_observed_at,
)


def _row(**overrides: str) -> dict[str, str]:
    row = {
        "road_name": "Mombasa Road",
        "observed_at": "2023-06-01",
        "vehicle_count": "48210",
        "average_speed_kmh": "",
        "count_type": "AADT",
        "source": "KeNHA",
        "source_url": "https://example.or.ke/counts.pdf",
        "osm_way_id": "",
    }
    row.update(overrides)
    return row


def test_road_names_are_compared_without_case_or_suffix():
    assert normalise_road_name("MOMBASA RD.") == normalise_road_name("Mombasa Road")
    assert normalise_road_name("Waiyaki Way") == normalise_road_name("waiyaki way")
    # A name that only differs by a real word must not collide.
    assert normalise_road_name("Jogoo Road") != normalise_road_name("Juja Road")


def test_a_bare_date_is_read_as_utc_midnight():
    assert parse_observed_at("2023-06-01") == datetime(2023, 6, 1, tzinfo=timezone.utc)


def test_a_full_timestamp_keeps_its_moment():
    parsed = parse_observed_at("2023-06-01T07:30:00+03:00")
    assert parsed.astimezone(timezone.utc).hour == 4


def test_a_complete_row_is_accepted():
    row = parse_count_row(_row(), line=2)

    assert row.road_name == "Mombasa Road"
    assert row.vehicle_count == 48210
    assert row.count_type == "AADT"
    assert row.source == "KeNHA"
    assert row.average_speed_kmh is None


def test_a_count_without_a_source_url_is_refused():
    with pytest.raises(CountRowError, match="source_url"):
        parse_count_row(_row(source_url=""), line=2)


def test_a_count_without_a_publisher_is_refused():
    with pytest.raises(CountRowError, match="source is empty"):
        parse_count_row(_row(source=""), line=2)


def test_an_unknown_count_type_is_refused():
    with pytest.raises(CountRowError, match="count_type"):
        parse_count_row(_row(count_type="somewhere between heavy and light"), line=2)


def test_an_impossible_count_is_refused():
    with pytest.raises(CountRowError, match="outside"):
        parse_count_row(_row(vehicle_count="4200000"), line=2)
    with pytest.raises(CountRowError, match="outside"):
        parse_count_row(_row(vehicle_count="-5"), line=2)


def test_a_row_with_no_measurement_is_refused():
    with pytest.raises(CountRowError, match="needs a vehicle_count"):
        parse_count_row(_row(vehicle_count="", average_speed_kmh=""), line=2)


def test_a_speed_only_row_is_accepted():
    row = parse_count_row(_row(vehicle_count="", average_speed_kmh="38.5"), line=2)

    assert row.vehicle_count is None
    assert row.average_speed_kmh == 38.5


def test_counts_attach_to_every_segment_of_that_road():
    rows = [parse_count_row(_row(), line=2)]
    index = {normalise_road_name("Mombasa Road"): [11, 12]}

    matched, unmatched = match_rows(rows, index, {})

    assert unmatched == []
    assert [segment_id for _, segment_id in matched] == [11, 12]


def test_an_unknown_road_is_reported_not_guessed():
    rows = [parse_count_row(_row(road_name="Nowhere Boulevard"), line=2)]

    matched, unmatched = match_rows(rows, {}, {})

    assert matched == []
    assert unmatched == ["Nowhere Boulevard"]


def test_an_osm_way_id_matches_the_exact_segment():
    rows = [parse_count_row(_row(road_name="Anything", osm_way_id="987"), line=2)]

    matched, unmatched = match_rows(rows, {}, {987: 5})

    assert unmatched == []
    assert matched[0][1] == 5
