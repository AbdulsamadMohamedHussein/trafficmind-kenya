from app.services.google_routes import decode_polyline


def test_decode_known_polyline():
    encoded = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
    expected = [[-120.2, 38.5], [-120.95, 40.7], [-126.453, 43.252]]
    assert decode_polyline(encoded) == expected


def test_decode_empty_polyline():
    assert decode_polyline("") == []
