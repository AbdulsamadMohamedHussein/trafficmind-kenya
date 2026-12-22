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
  <img alt="pytest" src="https://img.shields.io/badge/pytest-130%20passing-20c99a">
  <img alt="Licence: MIT" src="https://img.shields.io/badge/licence-MIT-20c99a">
  <img alt="Live traffic" src="https://img.shields.io/badge/live%20traffic-TomTom-ef4444">
  <img alt="Road data" src="https://img.shields.io/badge/road%20data-OpenStreetMap%20ODbL-7ebc6f?logo=openstreetmap&logoColor=white">
  <img alt="Stage" src="https://img.shields.io/badge/stage-development%20MVP-f59e0b">
</p>

<h1 align="center">TrafficMind AI Kenya</h1>

<p align="center"><em>See the road ahead — with Kenyan roads, and honest data.</em></p>

TrafficMind AI is a full-stack mobility pilot for Kenya. You enter a start and a destination, and it draws the driving route on an OpenStreetMap view — flat or tilted over real terrain — colours the roads by how busy they are right now, shows police stations, hospitals, schools, government offices, embassies, airports, bus stops and shopping places around you, samples the weather and air quality along the way, and tells you at what time you would arrive in East Africa Time.

It is built around one rule: **never present data you do not have as if you had it.** Where a number is live it says so and names the provider; where a number is a research benchmark it is labelled as one, in the API and on the screen.

---

## Highlights

- **Live congestion colours.** Roads turn red where traffic is heavy, amber when busy, and green where the road is flowing, using TomTom Flow Segment Data. A legend and the provider credit sit under the map.
- **Traffic at a glance.** A summary card counts how many of the measured roads are heavy, busy or flowing, names the worst road with its current and free-flow speed, and stamps the reading time in EAT. When the provider cannot measure a road it is left out of the count, not guessed.
- **Reported incidents on your route.** TomTom Traffic Incidents is asked for the journey's own bounding box, and every report whose geometry comes within 400 m of the chosen line is listed with its category, the road it runs between, the provider's own description ("Stationary traffic", "Roadworks", "Road closed"), the delay in minutes and its distance off the line. Reports are ranked by severity, then delay, then proximity. A route with nothing listed says so, and the card repeats that no incident means nothing was *reported* — the live colours above remain the source for how fast traffic actually moves.
- **Choose between route alternatives.** When the routing provider offers more than one line, they appear as cards with duration, distance and the extra minutes over the fastest. Picking one re-draws the map, the matched roads, the live colours, the weather samples and the forecasts for that route; the routes you did not pick stay on the map as faint dashed guides.
- **Roads on your route, not just a line.** The route is matched against 3,210 Nairobi road segments in PostGIS with a geodesic buffer, and the matched segments are returned with their geometry so they can be drawn.
- **Journey planning with live position.** Alternatives from your start point, arrival clock time in EAT (UTC+3), and optional browser geolocation tracking that re-routes from where the vehicle actually is once it has moved 200 m, at most once a minute. While tracking, a **NEAR YOU NOW** line names the nearest mapped police station and hospital to the device, refetched only when the position moves about a kilometre.
- **Weather along the route.** Open-Meteo is sampled at the origin, along the geometry and at the destination, with a journey summary.
- **Benchmark forecasts beside your route.** Gradient boosting, LSTM and STGCN speed forecasts are shown as `BENCHMARK DEMO`, because they are trained on US freeway data, not Kenyan observations.
- **Grounded assistant, with an honest fallback.** Retrieval picks the closest Kenyan road-safety documents, and when an `OPENAI_API_KEY` is configured the model writes the answer **from those documents only**, citing them as [1], [2] and refusing to answer beyond them. The source list is always shown. Without a key — or when the model call fails, including an account with no credits left — the assistant returns the retrieved passages quoted with their names and reports `llm_used: false` with the reason, so a model outage never turns into an uncited claim.
- **No blank panels.** While a request is in flight the affected sections show skeletons instead of empty boxes or `--` tiles, and when a provider genuinely has nothing to say the page says so in plain language — "No OpenStreetMap road segments matched this route", "Weather could not be loaded for this journey", or the exact reason live colours are unavailable.
- **Shareable journeys.** Every successful search is written to the URL as `?from=…&to=…`, so opening the link re-runs that journey and the back button steps between earlier trips. A `Copy journey link` button copies the current URL, and `Copy trip summary` copies a plain-text snapshot — route, estimate, live bands with their EAT reading time, reported incidents, air quality, fuel cost and the link — for WhatsApp or SMS. The same text is posted straight into a chat by `Send on WhatsApp`. No state lives only in memory.
- **Home and Work shortcuts.** Two trips saved in the browser only; one click loads the commute, `Set` replaces it with the current form, and nothing is uploaded.
- **Flat or 3D map.** A 2D/3D switch tilts the camera over real terrain from free Mapzen/AWS elevation tiles, with the basemap's building extrusions appearing at street zoom. A `Fly the route` button runs a marker along the chosen line for ten seconds while the camera follows. Terrain is camera-only: the route, traffic bands and landmark dots are the same data in both views.
- **Places that matter on Kenyan roads.** Eight switchable landmark layers — police, hospitals, schools, government offices, embassies, airports, bus stops and shopping — drawn from **4,082 OpenStreetMap places** seeded into PostGIS. Each layer shows how many are in the current view, clicking a dot opens its name and category, a nearest list re-centres the map, and a `Route here` action in the popup turns that place into the destination and re-runs the journey. Counts are per view; `0` means OpenStreetMap has nothing mapped there, not that the layer failed.
- **Along your route, and take it with you.** The four closest police stations, hospitals and embassies within 800 m of the chosen line are listed with their offset, a **SCHOOLS ON THIS ROUTE** card lists up to three mapped schools within 1 km, and an **IF YOU NEED HELP** card names the nearest mapped police station and hospital anywhere in the journey's area, with tap-to-call links to Kenya's 999 and 112 lines. That card is explicit that these are OpenStreetMap records, not a dispatch service, and the schools card notes that opening hours and term dates are not live. The journey can also be exported: an `.ics` calendar entry (leaving now, router estimate as the end) and the route geometry as `.gpx`. Neither export claims to contain live traffic.
- **Departure planner and time budget.** Leave-by times for the next 3 hours and a calendar deadline are computed in EAT, and a "where the time goes" card splits the router's duration into moving time and measured delay, naming the roads responsible.
- **Fuel cost at regulated prices.** Litres are a stated 8 L/100 km planning assumption; the price per litre is EPRA's published maximum retail cap for the 15 Dec 2026 – 14 Jan 2027 cycle, selectable by grade and by town (Nairobi 223.96, Mombasa 220.81, Mandera 244.62 for petrol). Each route alternative carries its own fuel cost, so the comparison is money as well as minutes, and the card states the tailpipe CO₂ that distance implies at 2.31 kg per litre of petrol or 2.68 kg per litre of diesel.
- **Environmental context.** Destination air quality (CAMS-modelled US AQI, PM2.5, PM10) and a six-hour rain outlook that also states the forecast temperature and rain chance **at your estimated arrival hour**, plus a daylight warning when the arrival falls outside today's sunrise and sunset. Each card names its source and says what it is not — modelled or forecast, never a roadside measurement.
- **Recorded readings, and an honest path to a Kenya model.** `app/jobs/collect_traffic_flow.py` samples TomTom Flow for the longest major Nairobi roads and stores time, speed, band, provider and closure flag in `traffic_observations`. The roads tab shows stored readings from the last 24 hours, and a `KENYA TRAINING DATA` card reports how much has been captured against the training thresholds (500 readings, 20 roads, 7 days, 12 hours of day). `app/jobs/train_kenya_model.py` refuses to train until those are met, and when it does train it records its validation error and provenance in `data/metadata/kenya_model.json`. Until then the forecasts above stay labelled `BENCHMARK DEMO`.
- **Computer vision that actually runs.** COCO-SSD (Apache-2.0) runs in the browser via TensorFlow.js: upload a photo and it counts cars, motorcycles, buses, trucks and bicycles, drawing boxes and confidences. The image never leaves the device. The panel states that the model is general-purpose, has never been trained on Kenyan roads, and counts one frame — not the road's live flow.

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
| Terrain and 3D buildings | Mapzen/AWS elevation tiles; OpenFreeMap basemap | Real data |
| Live congestion bands | TomTom Flow Segment Data | Real observations, requires a key |
| Reported incidents (jams, works, closures) | TomTom Traffic Incidents | Real provider reports, requires a key; an empty list is not proof of a clear road |
| Recorded congestion history | TomTom Flow, captured by `app.jobs.collect_traffic_flow` | Real observations, only while the collector runs |
| Weather now and along the route | Open-Meteo | Real data (spatial grid, not per lane) |
| Air quality | Open-Meteo CAMS model | Modelled, **not** a roadside sensor |
| Sunrise, sunset, hourly rain | Open-Meteo | Computed or forecast, not observed |
| Fuel prices | EPRA regulated maximum retail caps, 15 Dec 2026 – 14 Jan 2027 | Real regulated prices; litres are a planning assumption |
| Landmarks (police, hospitals, schools, …) | OpenStreetMap via Overpass, seeded into PostGIS | Real mapped places, not a live service status |
| Assistant answers | OpenAI chat model reading the retrieved Kenyan documents, or those documents quoted directly | Generated text **only** from the cited sources; a missing key or a failed call falls back to the quotes |
| Address search, geocoding | Photon (OpenStreetMap) and Nominatim | Real data |
| Driving routes | OSRM demonstration server, or Google Routes API if a key is set | Provider estimates, traffic-aware only with Google |
| Arrival clock time | Computed from the route duration in `Africa/Nairobi` | Arithmetic on a provider estimate |
| Speed forecasts | Gradient boosting, LSTM, STGCN trained on METR-LA / PEMS-BAY | Benchmark demo, **not** Kenyan predictions |
| Kenyan historical traffic observations | — | Captured by the collector; no trained Kenyan model yet |
| Computer vision | COCO-SSD in the browser (TensorFlow.js) | Working detector, general-purpose model, not Kenya-trained |

The benchmark datasets are United States freeway data published under CC BY 4.0 on Zenodo (doi 10.5281/zenodo.5146275). They validate the pipeline; they are never reported as Kenyan traffic.

## Architecture

```
Browser — React 18 + TypeScript + MapLibre GL JS (OpenFreeMap vector tiles)
   │  fetch /api/v1/...
   ▼
FastAPI app (backend/app)
   ├─ journeys     routing + road matching     → Nominatim, OSRM or Google Routes, PostGIS
   ├─ traffic      live colours + history      → TomTom Flow Segment Data, traffic_observations
   ├─ weather      now and along the route     → Open-Meteo
   ├─ environment  air quality, daylight, rain → Open-Meteo (CAMS forecast)
   ├─ landmarks    police, hospitals, schools… → PostGIS places (seeded from OSM)
   ├─ places       Kenya-biased autocomplete   → Photon
   ├─ predictions  benchmark speed forecasts   → scikit-learn, PyTorch, stored batches
   └─ assistant    document question answering → pgvector retrieval (+ optional LLM)
   ▼
PostgreSQL 15 + PostGIS  (road_segments, places, traffic_observations, weather_observations,
                          traffic_predictions, knowledge_documents)
```

## Tech stack

| Layer | Choice |
| --- | --- |
| Frontend | React 18.3, TypeScript 5.7, Vite 6, MapLibre GL JS 5 |
| Browser ML | TensorFlow.js with COCO-SSD (object detection) |
| Backend | Python 3.11, FastAPI 0.115, Pydantic 2, HTTPX |
| Data | PostgreSQL 15 + PostGIS (host port 5434), SQLAlchemy 2, Alembic, pgvector |
| Machine learning | scikit-learn, XGBoost, PyTorch (LSTM, STGCN) |
| Live traffic | TomTom Flow Segment Data |
| Weather and environment | Open-Meteo, Open-Meteo Air Quality (CAMS) |
| Terrain and basemap | Mapzen/AWS terrain tiles, OpenFreeMap |
| Infrastructure | Docker Compose, Redis |

## Repository layout

```
backend/
  app/api/          FastAPI routers (journeys, traffic, weather, environment, landmarks,
                    places, predictions, assistant, status)
  app/services/     provider clients and domain logic (tomtom, google_routes, road_matching, ...)
  app/jobs/         seeding and batch jobs (OSM road segments, OSM places, traffic capture)
  alembic/          schema migrations
  tests/            pytest suite
frontend/
  src/App.tsx       dashboard, journey flow and data wiring
  src/maps/         MapLibre map (2D/3D, traffic bands, landmarks, fly-through)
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

Seed the landmark layers used by the map (police, hospitals, schools, government, embassies, airports, bus stops, shopping):

```powershell
.\.venv\Scripts\python.exe -m app.jobs.seed_places --bbox=-1.45,36.65,-1.16,37.05
```

The Overpass responses are cached in `data/raw/osm/`; re-runs skip ways and places already stored, and `--refresh` re-downloads.

Capture traffic history (needs `TOMTOM_API_KEY`):

```powershell
.\.venv\Scripts\python.exe -m app.jobs.collect_traffic_flow --limit 40 --loop-minutes 15
```

Forty roads per pass, roughly 96 passes a day — check the provider quota before shortening the interval. Without `--loop-minutes` the job runs once and exits, which is what a Task Scheduler entry should call.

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
| `OPENAI_API_KEY` | No | Lets the assistant write answers; without it the retrieved documents are quoted instead |
| `LLM_MODEL` | No | Chat model for the assistant, default `gpt-4.1-mini` |
| `LLM_PROXY` | No | Proxy for the model call only, for networks where `api.openai.com` is not reachable directly |
| `REDIS_URL` | No | Cache and queue backend |
| `VITE_API_BASE_URL` | No | Frontend-only, in `frontend/.env`; defaults to `http://localhost:8000` |

**Keys belong on the server.** Only `VITE_API_BASE_URL` is a frontend variable, because every `VITE_*` value is compiled into the browser bundle. A TomTom or Google key placed there would be public.

### Google Routes key, done safely

Google routing is optional; without a key the app uses OSRM and says so. To enable traffic-aware ETAs:

1. In Google Cloud, enable **Routes API** (not the legacy Directions API) and make sure billing is active.
2. Create a key and restrict it twice: **API restriction → Routes API only**, **application restriction → IP addresses** with the server's public IP. Do not use HTTP-referrer restrictions; the backend calls Google, not the browser.
3. Put it in the root `.env` as `GOOGLE_MAPS_API_KEY=…`, then restart the backend.
4. Verify before trusting it:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.jobs.verify_google_routes
```

The check sends one small Nairobi request and names the cause of a 400/401/403/429 without printing the key. `GET /api/v1/health` also reports `google_routes_configured`, and a journey preview's `provider` flips from `osrm` to `google`.

Set a budget alert and a quota cap in Google Cloud first: a traffic-aware route is a paid call, and a public URL can spend real money.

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
| GET | `/api/v1/traffic/history?segment_ids=…&hours=24` | Stored flow readings captured by the collector |
| POST | `/api/v1/traffic/incidents` | TomTom incidents on a route, or across Nairobi when no route is sent |
| GET | `/api/v1/landmarks/categories` | The eight landmark categories |
| GET | `/api/v1/landmarks?south=&west=&north=&east=&categories=` | Places in a bounding box, limit per category |
| GET | `/api/v1/environment/air-quality?latitude=&longitude=` | CAMS air quality at a point |
| GET | `/api/v1/environment/daylight?latitude=&longitude=` | Today's sunrise and sunset in EAT |
| GET | `/api/v1/environment/rain-outlook?latitude=&longitude=&hours=6` | Hourly rain forecast from the current hour |
| GET | `/api/v1/places/autocomplete?q=` | Kenya-biased place suggestions |
| GET | `/api/v1/predictions/status?model=` | Model metadata and whether it is a Kenya model |
| GET | `/api/v1/predictions/kenya-readiness` | Captured-observation coverage against the training thresholds |
| POST | `/api/v1/predictions/for-segments?model=` | Benchmark forecasts for a list of segments |
| GET | `/api/v1/predictions/segments/{segment_id}?model=` | Latest stored prediction batch for one segment |
| POST | `/api/v1/assistant/ask` | Question answering over Kenyan road-safety documents |
| GET | `/api/v1/assistant/documents` | Knowledge base inventory |

`model` accepts `gradient-boosting`, `lstm` or `stgcn`.

## Tests and checks

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q          # 130 passing at the time of writing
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

### A Kenyan model, when the data justifies it

The benchmark commands above validate the pipeline. Training on Kenya uses the observations the collector has captured, and refuses to run while they are too thin:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.jobs.train_kenya_model --dry-run   # report readiness only
.\.venv\Scripts\python.exe -m app.jobs.train_kenya_model            # train when ready
```

Readiness requires **500 readings across 20 roads, 7 days and 12 hours of day**; the dry run prints exactly what is missing. A successful run writes `ml_training/checkpoints/kenya_gradient_boosting.joblib` and a provenance file with the observation window, features, target and validation MAE/RMSE beside a naive mean baseline. At the time of writing the table holds 39 readings from one hour, so the job correctly declines to train and the app continues to serve benchmark demo forecasts, labelled as such.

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
- **Open-Meteo** — weather observations and forecasts, plus CAMS air quality, sunrise/sunset and hourly rain, CC BY 4.0.
- **Mapzen / AWS Terrain Tiles** — elevation data behind the 3D view, free and open.
- **OpenFreeMap** — key-free vector basemap styles derived from OpenStreetMap data.
- **EPRA** — regulated maximum retail fuel prices; the figure shown is the published cap for the named period, typed into the source, not scraped live.
- **COCO-SSD (TensorFlow.js)** — Apache-2.0 object detector run locally in the browser.
- **Photon and Nominatim** — address search and geocoding; both are public services with usage policies, so requests are polite and biased to Kenya. Journey searches try Nominatim first, fall back to Photon when it is busy or rate limiting, and cache each resolved place for ten minutes, so one throttled provider cannot stop a journey.
- **OSRM demonstration server** — suitable for light development use only; set `GOOGLE_MAPS_API_KEY` or host your own instance before relying on it.
- **METR-LA / PEMS-BAY** — research benchmarks, CC BY 4.0, doi 10.5281/zenodo.5146275.

## Roadmap

1. Keep the traffic collector running until the readiness thresholds are met, then train the Kenya model and surface its validation error beside each forecast.
2. Extend the seeded road network and landmark layers beyond Nairobi (Mombasa, Kisumu, Nakuru, Eldoret).
3. Cover more route modes: matatu corridors, boda-boda access, school zones.
4. Replace the general-purpose COCO-SSD detector with a model trained on Kenyan camera angles and vehicle types, once labelled data exists.
5. Hardening for deployment: secrets management, rate limiting, background job scheduling, caching.
6. Publish the current EPRA cycle automatically instead of the price table being updated by hand.

## Principles

- Build, test, document and commit each feature separately.
- Never commit API keys, passwords, private datasets or model credentials.
- Never present simulated, benchmark or missing traffic data as real observations.
- If a capability is not configured, say so in the product and in the API — and degrade honestly.

## Licence

Released under the [MIT License](LICENSE) © 2026 Abdulsamad Mohamed Hussein. You are free to use, modify and redistribute the code, provided the copyright notice and permission notice are kept.

The MIT licence covers the source code in this repository only. Third-party data and services keep their own terms, as listed under [data sources and attribution](#data-sources-and-attribution) — notably OpenStreetMap (ODbL 1.0), TomTom, Open-Meteo (CC BY 4.0) and the METR-LA / PEMS-BAY benchmarks (CC BY 4.0). Attribution shown in the UI must stay in place.
