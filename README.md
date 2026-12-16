<p align="center">
  <img src="docs/banner.svg" alt="TrafficMind AI Kenya — live congestion, routing and weather for Kenyan roads" width="100%">
</p>

<p align="center">
  <img alt="Python 3.11" src="https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white">
  <img alt="React 18" src="https://img.shields.io/badge/React-18.3-61DAFB?logo=react&logoColor=041b18">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-5.7-3178C6?logo=typescript&logoColor=white">
  <img alt="PostgreSQL and PostGIS" src="https://img.shields.io/badge/PostgreSQL-PostGIS-4169E1?logo=postgresql&logoColor=white">
</p>

<p align="center">
  <img alt="pytest" src="https://img.shields.io/badge/pytest-74%20passing-20c99a">
  <img alt="Licence: MIT" src="https://img.shields.io/badge/licence-MIT-20c99a">
  <img alt="Live traffic" src="https://img.shields.io/badge/live%20traffic-TomTom-ef4444">
  <img alt="Road data" src="https://img.shields.io/badge/road%20data-OpenStreetMap%20ODbL-7ebc6f?logo=openstreetmap&logoColor=white">
  <img alt="Stage" src="https://img.shields.io/badge/stage-development%20MVP-f59e0b">
</p>

<h1 align="center">TrafficMind AI Kenya</h1>

<p align="center"><em>See the road ahead — with Kenyan roads, and honest data.</em></p>

TrafficMind AI is a full-stack mobility pilot for Kenya. You enter a start and a destination, and it draws the driving route on an OpenStreetMap view, colours the roads by how busy they are right now, samples the weather along the way, and tells you at what time you would arrive in East Africa Time.

It is built around one rule: **never present data you do not have as if you had it.** Where a number is live it says so and names the provider; where a number is a research benchmark it is labelled as one, in the API and on the screen.

---

## Highlights

- **Live congestion colours.** Roads turn red where traffic is heavy, amber when busy, and green where the road is flowing, using TomTom Flow Segment Data. A legend and the provider credit sit under the map.
- **Traffic at a glance.** A summary card counts how many of the measured roads are heavy, busy or flowing, names the worst road with its current and free-flow speed, and stamps the reading time in EAT. When the provider cannot measure a road it is left out of the count, not guessed.
- **Choose between route alternatives.** When the routing provider offers more than one line, they appear as cards with duration, distance and the extra minutes over the fastest. Picking one re-draws the map, the matched roads, the live colours, the weather samples and the forecasts for that route; the routes you did not pick stay on the map as faint dashed guides.
- **Roads on your route, not just a line.** The route is matched against 3,210 Nairobi road segments in PostGIS with a geodesic buffer, and the matched segments are returned with their geometry so they can be drawn.
- **Journey planning with live position.** Alternatives from your start point, arrival clock time in EAT (UTC+3), and optional browser geolocation tracking that re-routes from where the vehicle actually is once it has moved 200 m, at most once a minute.
- **Weather along the route.** Open-Meteo is sampled at the origin, along the geometry and at the destination, with a journey summary.
- **Benchmark forecasts beside your route.** Gradient boosting, LSTM and STGCN speed forecasts are shown as `BENCHMARK DEMO`, because they are trained on US freeway data, not Kenyan observations.
- **Grounded assistant.** Retrieval-augmented answers over local Kenyan road-safety documents, with the source list shown.
- **No blank panels.** While a request is in flight the affected sections show skeletons instead of empty boxes or `--` tiles, and when a provider genuinely has nothing to say the page says so in plain language — "No OpenStreetMap road segments matched this route", "Weather could not be loaded for this journey", or the exact reason live colours are unavailable.
- **Shareable journeys.** Every successful search is written to the URL as `?from=…&to=…`, so opening the link re-runs that journey and the back button steps between earlier trips. A `Copy journey link` button copies the current URL; no state lives only in memory.

## How the congestion colours work

Every colour on the map comes from an observation, never from a model guess.

| Band | Condition (current speed ÷ free-flow speed) | Map colour |
| --- | --- | --- |
| `heavy` | below 40% | Red |
| `moderate` | 40% – 60% | Amber |
| `light` | 60% – 80% | Light green |
| `free_flow` | 80% and above | Green |

The flow chart behind it:

1. The frontend sends the matched segment IDs to `GET /api/v1/traffic/flow?segment_ids=…` (up to 15 per call).
2. For each segment the backend takes a point **on** the stored road geometry (`ST_ClosestPoint` of its centroid, so a curved road does not produce a point off the tarmac) and asks TomTom for the current and free-flow speed at that point.
3. The speeds are banded with the rule above and returned with the provider name and the observation time.

Three behaviours are deliberate:

- **No key, no colours.** Without `TOMTOM_API_KEY` the endpoint answers `503` with an explanation and the map stays uncoloured. It does not fall back to a stored prediction or an "average" speed.
- **A segment the provider cannot describe is dropped**, not shaded with a guess.
- **The key never reaches the browser.** The frontend calls this project's backend; only the backend holds the key, so nothing billable ships inside the JavaScript bundle.

A free TomTom developer tier covers roughly 2,500 flow requests per day; one journey colouring 15 roads costs 15 calls.

**Known limitation, stated openly:** speeds come from the road nearest to the point in TomTom's own network, while the road *name* comes from our OpenStreetMap segment. Near the edge of the CBD a reading can therefore belong to the elevated Expressway beside the named street.

## What is real, and what is a demonstration

| Layer | Source | Status |
| --- | --- | --- |
| Map tiles, road geometry | OpenStreetMap contributors, ODbL 1.0 | Real data |
| Live congestion bands | TomTom Flow Segment Data | Real observations, requires a key |
| Weather now and along the route | Open-Meteo | Real data (spatial grid, not per lane) |
| Address search, geocoding | Photon (OpenStreetMap) and Nominatim | Real data |
| Driving routes | OSRM demonstration server, or Google Routes API if a key is set | Provider estimates, traffic-aware only with Google |
| Arrival clock time | Computed from the route duration in `Africa/Nairobi` | Arithmetic on a provider estimate |
| Speed forecasts | Gradient boosting, LSTM, STGCN trained on METR-LA / PEMS-BAY | Benchmark demo, **not** Kenyan predictions |
| Kenyan historical traffic observations | — | None ingested; the `traffic_observations` table is empty |
| Computer vision | — | Scaffold only, no datasets yet |

The benchmark datasets are United States freeway data published under CC BY 4.0 on Zenodo (doi 10.5281/zenodo.5146275). They validate the pipeline; they are never reported as Kenyan traffic.

## Architecture

```
Browser — React 18 + TypeScript + Leaflet (OpenStreetMap tiles)
   │  fetch /api/v1/...
   ▼
FastAPI app (backend/app)
   ├─ journeys     routing + road matching     → Nominatim, OSRM or Google Routes, PostGIS
   ├─ traffic      live congestion colours     → TomTom Flow Segment Data
   ├─ weather      now and along the route     → Open-Meteo
   ├─ places       Kenya-biased autocomplete   → Photon
   ├─ predictions  benchmark speed forecasts   → scikit-learn, PyTorch, stored batches
   └─ assistant    document question answering → pgvector retrieval (+ optional LLM)
   ▼
PostgreSQL 15 + PostGIS  (road_segments, traffic_observations, weather_observations,
                          traffic_predictions, knowledge_documents)
```

## Tech stack

| Layer | Choice |
| --- | --- |
| Frontend | React 18.3, TypeScript 5.7, Vite 6, Leaflet 1.9 |
| Backend | Python 3.11, FastAPI 0.115, Pydantic 2, HTTPX |
| Data | PostgreSQL 15 + PostGIS (host port 5434), SQLAlchemy 2, Alembic, pgvector |
| Machine learning | scikit-learn, XGBoost, PyTorch (LSTM, STGCN) |
| Live traffic | TomTom Flow Segment Data |
| Weather | Open-Meteo |
| Infrastructure | Docker Compose, Redis |

## Repository layout

```
backend/
  app/api/          FastAPI routers (journeys, traffic, weather, places, predictions, assistant, status)
  app/services/     provider clients and domain logic (tomtom, google_routes, road_matching, ...)
  app/jobs/         seeding and batch jobs (OSM road segments)
  alembic/          schema migrations
  tests/            pytest suite
frontend/
  src/App.tsx       dashboard, journey flow and data wiring
  src/maps/         Leaflet map component
  src/components/   place autocomplete
docs/banner.svg     README banner
data/               download cache, processed data, figures (raw data is git-ignored)
ml_training/        benchmark training and evaluation entry points
```

## Run it locally

**Prerequisites:** Python 3.11+, Node.js 20+, Docker Desktop.

### 1. Database

From the project root:

```powershell
docker compose up -d
```

PostGIS is published on host port **5434**, because port 5433 is used by another local project.

### 2. Backend

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

API documentation: <http://localhost:8000/docs>

### 3. Frontend

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. If that port is taken, Vite uses **5174**, which is also allowed by the CORS list.

### 4. Optional data and keys

Seed the Nairobi road network (motorway, trunk, primary, secondary, tertiary):

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.jobs.seed_road_segments
```

The Overpass response is cached in `data/raw/osm/nairobi_roads.json`; re-runs skip ways already stored by OpenStreetMap id, and `--refresh` re-downloads.

Then copy `.env.example` to `.env` in the root and fill in what you need (see below).

## Configuration

All backend settings are read from the root `.env`. Never commit it — it is git-ignored.

| Variable | Required | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | Yes | SQLAlchemy URL for the PostGIS database |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Yes | Used by `docker compose` |
| `CORS_ORIGINS` | Yes | Origins allowed to call the API (development allows 5173 and 5174) |
| `TOMTOM_API_KEY` | For colours | Enables `GET /traffic/flow`; without it the map stays uncoloured and reports why |
| `GOOGLE_MAPS_API_KEY` | No | Switches routing to traffic-aware Google Routes |
| `OPENAI_API_KEY`, `LLM_MODEL` | No | Upgrades the assistant from retrieval-only to generated answers |
| `REDIS_URL` | No | Cache and queue backend |
| `VITE_API_BASE_URL` | No | Frontend-only, in `frontend/.env`; defaults to `http://localhost:8000` |

**Keys belong on the server.** Only `VITE_API_BASE_URL` is a frontend variable, because every `VITE_*` value is compiled into the browser bundle. A TomTom or Google key placed there would be public.

## API reference

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/health` | Service and dependency health |
| GET | `/api/v1/weather?latitude=&longitude=` | Weather at one point |
| POST | `/api/v1/weather/route` | Weather sampled along a route geometry |
| POST | `/api/v1/routes/preview` | Route alternatives between two places (or from a live position) |
| POST | `/api/v1/routes/segments` | Match route geometry to stored road segments, with geometry |
| GET | `/api/v1/traffic/status` | Whether a live flow provider is configured |
| GET | `/api/v1/traffic/flow?segment_ids=1,2,3` | Live speeds and congestion bands for up to 15 segments |
| GET | `/api/v1/places/autocomplete?q=` | Kenya-biased place suggestions |
| GET | `/api/v1/predictions/status?model=` | Model metadata and whether it is a Kenya model |
| POST | `/api/v1/predictions/for-segments?model=` | Benchmark forecasts for a list of segments |
| GET | `/api/v1/predictions/segments/{segment_id}?model=` | Latest stored prediction batch for one segment |
| POST | `/api/v1/assistant/ask` | Question answering over Kenyan road-safety documents |
| GET | `/api/v1/assistant/documents` | Knowledge base inventory |

`model` accepts `gradient-boosting`, `lstm` or `stgcn`.

## Tests and checks

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q          # 74 passing at the time of writing
.\.venv\Scripts\python.exe -m alembic check      # schema matches the models

cd ..\frontend
npm run build                                    # tsc --noEmit && vite build
```

Provider calls are faked in the tests, so the suite never needs a network connection, an API key or live traffic.

## Machine learning pipeline

Benchmark forecasting runs use METR-LA (Los Angeles) and PEMS-BAY (San Francisco Bay Area), CC BY 4.0, published on Zenodo (doi 10.5281/zenodo.5146275). They validate the pipeline and are never presented as Kenyan traffic data.

```powershell
backend\.venv\Scripts\python.exe -m ml_training.run_baselines --dataset metr-la --download
backend\.venv\Scripts\python.exe -m ml_training.run_baselines --dataset metr-la --sensors 10 --horizons 1,3,6 --models persistence,historical-mean,ridge,random-forest,gradient-boosting --plots --register-db
backend\.venv\Scripts\python.exe -m ml_training.run_deep --dataset metr-la --sensors 10 --horizons 1,3,6
backend\.venv\Scripts\python.exe -m ml_training.run_stgcn --dataset metr-la --sensors 10 --horizons 1,3,6
```

Horizons are 5-minute steps (1 = 5 min, 3 = 15 min, 6 = 30 min). Models are compared on identical chronological splits and every learned parameter is fitted on the training window only.

Outputs: `data/metadata/<dataset>_dataset.json` (provenance), `data/metadata/experiments/*.json` (metrics), `data/metadata/figures/*.png` (charts), `ml_training/checkpoints/*.joblib` (models, git-ignored). Benchmark speeds are recorded in mph and converted to km/h at the API boundary, so every `_kmh` field really is km/h.

## Database migrations

The schema is managed by Alembic in `backend/alembic`. From the backend folder:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe the change"
```

Never edit production tables by hand: change `app/models.py`, generate a migration, review it, then apply it.

## Data sources and attribution

- **OpenStreetMap** — map tiles, road geometry and place data, © OpenStreetMap contributors, [ODbL 1.0](https://www.openstreetmap.org/copyright). Attribution is shown in the UI and required on any reuse.
- **TomTom** — live flow speeds via Flow Segment Data; live readings carry the provider credit.
- **Open-Meteo** — weather observations and forecasts, CC BY 4.0.
- **Photon and Nominatim** — address search and geocoding; both are public services with usage policies, so requests are polite and biased to Kenya. Journey searches try Nominatim first, fall back to Photon when it is busy or rate limiting, and cache each resolved place for ten minutes, so one throttled provider cannot stop a journey.
- **OSRM demonstration server** — suitable for light development use only; set `GOOGLE_MAPS_API_KEY` or host your own instance before relying on it.
- **METR-LA / PEMS-BAY** — research benchmarks, CC BY 4.0, doi 10.5281/zenodo.5146275.

## Roadmap

1. Ingest Kenyan traffic observations so forecasting can be trained on Kenya rather than on a benchmark.
2. Extend the seeded road network beyond Nairobi (Mombasa, Kisumu, Nakuru, Eldoret).
3. Cover more route modes: matatu corridors, boda-boda access, school zones.
4. Computer vision on Kenyan camera feeds, once labelled datasets exist.
5. Hardening for deployment: secrets management, rate limiting, background jobs, caching.

## Principles

- Build, test, document and commit each feature separately.
- Never commit API keys, passwords, private datasets or model credentials.
- Never present simulated, benchmark or missing traffic data as real observations.
- If a capability is not configured, say so in the product and in the API — and degrade honestly.

## Licence

Released under the [MIT License](LICENSE) © 2026 Abdulsamad Mohamed Hussein. You are free to use, modify and redistribute the code, provided the copyright notice and permission notice are kept.

The MIT licence covers the source code in this repository only. Third-party data and services keep their own terms, as listed under [data sources and attribution](#data-sources-and-attribution) — notably OpenStreetMap (ODbL 1.0), TomTom, Open-Meteo (CC BY 4.0) and the METR-LA / PEMS-BAY benchmarks (CC BY 4.0). Attribution shown in the UI must stay in place.
