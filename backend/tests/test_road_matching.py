import pytest

from app.services.road_matching import build_route_wkt


def test_build_route_wkt_formats_ewkt():
    wkt = build_route_wkt([[36.8219, -1.2921], [36.9278, -1.3192]])
    assert wkt == "SRID=4326;LINESTRING(36.821900 -1.292100, 36.927800 -1.319200)"


def test_build_route_wkt_requires_two_points():
    with pytest.raises(ValueError):
        build_route_wkt([[36.8219, -1.2921]])


def test_build_route_wkt_rejects_bad_pair():
    with pytest.raises(ValueError):
        build_route_wkt([[36.8219, -1.2921], [36.9]])


def test_build_route_wkt_rejects_out_of_range():
    with pytest.raises(ValueError):
        build_route_wkt([[36.8219, -1.2921], [200.0, -1.3]])
