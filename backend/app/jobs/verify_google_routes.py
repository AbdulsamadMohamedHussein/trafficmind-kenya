"""Check a Google Maps key against the real Routes API.

Configuration mistakes here are almost always one of four things: the Routes
API is not enabled, billing is off, the key is restricted to the wrong API, or
it is restricted to the wrong IP. This script sends one small Nairobi request
and turns the response into that list, without ever printing the key.

Run from the backend folder:
    .\\.venv\\Scripts\\python.exe -m app.jobs.verify_google_routes
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any

import httpx

from app.core import config  # noqa: F401  (importing loads the root .env)
from app.services.google_routes import ROUTES_ENDPOINT, google_routes_configured

FIELD_MASK = "routes.duration,routes.distanceMeters,routes.description"

HINTS = {
    400: "The request was rejected. Check that Routes API (not Directions) is the enabled API for this key.",
    401: "The key was not accepted. It may be deleted, or the API key header is not being sent.",
    403: "Permission denied. Usually: Routes API not enabled, billing not active, or the key's API/IP restrictions exclude this server.",
    429: "Quota exceeded. Raise the quota or wait for the daily reset.",
}


def body() -> dict[str, Any]:
    return {
        "origin": {"location": {"latLng": {"latitude": -1.2921, "longitude": 36.8219}}},
        "destination": {"location": {"latLng": {"latitude": -1.3191, "longitude": 36.7074}}},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE_OPTIMAL",
        "computeAlternativeRoutes": False,
        "polylineQuality": "LOW_QUALITY",
        "units": "METRIC",
        "languageCode": "en-KE",
    }


async def check() -> int:
    if not google_routes_configured():
        print("GOOGLE_MAPS_API_KEY is empty in the root .env.")
        print("Add the key, restart the backend, then run this again.")
        return 1

    key = os.getenv("GOOGLE_MAPS_API_KEY", "").strip()
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        response = await client.post(
            ROUTES_ENDPOINT,
            json=body(),
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": key,
                "X-Goog-FieldMask": FIELD_MASK,
            },
        )

    if response.status_code == 200:
        routes = response.json().get("routes", [])
        if not routes:
            print("HTTP 200 but no routes were returned. Try different coordinates.")
            return 1
        first = routes[0]
        print("Google Routes API is working.")
        print(f"  duration {first.get('duration')} · distance {first.get('distanceMeters')} m")
        print("  The backend will now prefer Google over OSRM for journey previews.")
        return 0

    print(f"Google Routes API answered HTTP {response.status_code}.")
    try:
        message = response.json().get("error", {}).get("message", "")
        if message:
            print(f"  {message}")
    except ValueError:
        print(f"  {response.text[:300]}")
    hint = HINTS.get(response.status_code)
    if hint:
        print(f"  {hint}")
    if response.status_code == 403:
        print("  Also confirm the key is restricted to the Routes API and to this machine's public IP,")
        print("  not to HTTP referrers — the browser never calls Google, the backend does.")
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(check()))
