from app.jobs.seed_road_segments import (
    haversine_km,
    iter_way_records,
    line_length_km,
    parse_speed_limit,
)

SAMPLE_PAYLOAD = {
    "elements": [
        {
            "type": "way",
            "id": 123456,
            "tags": {"highway": "primary", "name": "Mombasa Road", "maxspeed": "80"},
            "geometry": [
                {"lat": -1.3200, "lon": 36.8500},
                {"lat": -1.3250, "lon": 36.8600},
                {"lat": -1.3300, "lon": 36.8700},
            ],
        },
        {
            "type": "way",
            "id": 999,
            "tags": {"highway": "residential", "name": "Ignored Street"},
            "geometry": [{"lat": -1.30, "lon": 36.80}, {"lat": -1.31, "lon": 36.81}],
        },
        {
            "type": "node",
            "id": 7,
            "tags": {"highway": "primary"},
        },
    ]
}


def test_haversine_matches_known_distance():
    # One degree of latitude is about 111.2 km.
    assert round(haversine_km(0.0, 0.0, 1.0, 0.0), 1) == 111.2


def test_line_length_sums_segments():
    coordinates = [(-1.32, 36.85), (-1.325, 36.86), (-1.33, 36.87)]
    assert round(line_length_km(coordinates), 2) == round(haversine_km(-1.32, 36.85, -1.325, 36.86) + haversine_km(-1.325, 36.86, -1.33, 36.87), 2)


def test_speed_limit_parsing():
    assert parse_speed_limit({"maxspeed": "50"}) == 50.0
    assert parse_speed_limit({"maxspeed": "50 km/h"}) == 50.0
    assert parse_speed_limit({"maxspeed": "30 mph"}) == 48.3
    assert parse_speed_limit({"maxspeed": "signals"}) is None
    assert parse_speed_limit({}) is None


def test_iter_way_records_filters_and_builds_wkt():
    records = list(iter_way_records(SAMPLE_PAYLOAD))
    assert len(records) == 1
    record = records[0]
    assert record["osm_way_id"] == 123456
    assert record["road_name"] == "Mombasa Road"
    assert record["road_class"] == "major"
    assert record["speed_limit_kmh"] == 80.0
    assert record["length_km"] > 0
    assert record["geometry"].startswith("SRID=4326;LINESTRING(36.85 -1.32")
    assert record["data_source"] == "OpenStreetMap (ODbL)"
