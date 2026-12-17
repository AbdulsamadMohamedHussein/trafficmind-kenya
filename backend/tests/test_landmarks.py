"""Tests for landmark seeding and the landmarks endpoint."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.jobs.seed_places import build_query, classify, iter_place_records
from app.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_an_element_with_two_tags_gets_the_more_specific_category():
    # An embassy is usually also tagged as a diplomatic office.
    assert classify({"amenity": "embassy", "office": "diplomatic"}) == "embassy"
    assert classify({"office": "government"}) == "government"
    assert classify({"highway": "bus_stop"}) == "bus_stop"


def test_an_unrelated_element_is_not_a_landmark():
    assert classify({"amenity": "bench"}) is None
    assert classify({}) is None


def test_nodes_and_way_centres_are_both_placed():
    payload = {
        "elements": [
            {"type": "node", "id": 1, "lat": -1.28, "lon": 36.82, "tags": {"amenity": "police"}},
            {
                "type": "way",
                "id": 2,
                "center": {"lat": -1.3, "lon": 36.9},
                "tags": {"aeroway": "aerodrome", "name": "Wilson Airport"},
            },
        ]
    }

    records = list(iter_place_records(payload))

    assert [record["category"] for record in records] == ["police", "airport"]
    airport = records[1]
    assert airport["name"] == "Wilson Airport"
    assert airport["latitude"] == pytest.approx(-1.3)
    assert airport["osm_type"] == "way"


def test_an_element_without_coordinates_or_name_is_handled():
    payload = {
        "elements": [
            {"type": "relation", "id": 3, "tags": {"amenity": "school"}},
            {"type": "node", "id": 4, "lat": -1.2, "lon": 36.8, "tags": {"amenity": "school"}},
        ]
    }

    records = list(iter_place_records(payload))

    assert len(records) == 1
    assert records[0]["name"] is None


def test_each_category_is_requested_separately():
    query = build_query(categories=("police",))

    assert 'nwr["amenity"="police"]' in query
    assert "bus_stop" not in query
    assert "out center tags" in query


def test_the_endpoint_rejects_an_inverted_box(client):
    response = client.get("/api/v1/landmarks?south=-1.1&west=36.9&north=-1.4&east=36.7")

    assert response.status_code == 422
    assert "south < north" in response.json()["detail"]


def test_the_endpoint_rejects_an_unknown_category(client):
    response = client.get("/api/v1/landmarks?south=-1.4&west=36.7&north=-1.1&east=36.9&categories=casino")

    assert response.status_code == 422
    assert "casino" in response.json()["detail"]


def test_the_category_list_is_served_for_the_map(client):
    response = client.get("/api/v1/landmarks/categories")

    assert response.status_code == 200
    keys = [item["key"] for item in response.json()["categories"]]
    assert keys[0] == "airport"
    assert {"police", "hospital", "school", "government", "embassy", "bus_stop", "shopping"} <= set(keys)
