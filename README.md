![TrafficMind AI Kenya](frontend/public/brand/trafficmind-logo.svg)

# TRAFFICMIND AI KENYA

Intelligent traffic analysis, route planning, weather integration and traffic prediction platform for Kenya.

INITIAL PILOT: Nairobi, with architecture designed for Mombasa, Kisumu, Nakuru, Eldoret and other Kenyan cities.

## TECHNOLOGY STACK
Frontend: React, TypeScript, Vite, Leaflet with OpenStreetMap tiles.
Backend: Python, FastAPI, HTTPX.
Database: PostgreSQL, PostGIS, SQLAlchemy, Alembic (host port 5434).
Infrastructure: Docker, Redis.
Weather: Open-Meteo.
Geocoding: OpenStreetMap Nominatim (routing) and Photon (address search), both keyless.
Routing: OSRM demonstration server (interim, Google Routes API optional).
Future AI: Scikit-learn, XGBoost, PyTorch, YOLO, OpenCV, RAG and LLM APIs.

## REQUIREMENTS
Python 3.11 or newer.
Node.js 20 or newer.
Docker Desktop.
VS Code.

## START DATABASE
From the project root run:
docker compose up -d

PostGIS is published on host port 5434 because port 5433 is used by another local project.

## DATABASE MIGRATIONS
The schema is managed by Alembic (backend/alembic). From the backend folder:
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe the change"

Never edit production tables by hand. Change app/models.py, generate a migration and review it before applying.

## START BACKEND
Open a PowerShell terminal:
cd backend
py -3.11 -m venv .venv
.\\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload

Backend documentation: http://localhost:8000/docs

## START FRONTEND
Open another PowerShell terminal:
cd frontend
npm install
npm run dev

Frontend: http://localhost:5173

## ENVIRONMENT
Copy .env.example to .env in the project root.
The local database uses the development credentials in that file. Change them before production.

No map or geocoding key is required. Map tiles and address search come from OpenStreetMap data: Leaflet renders the tiles, and the backend proxies Photon for suggestions. Copy frontend/.env.example to frontend/.env if you need to override VITE_API_BASE_URL.

Google Maps and Google Routes remain optional upgrades. Setting GOOGLE_MAPS_API_KEY in the root .env switches routing to the Google Routes API; it is never exposed to the browser.

## CURRENT MVP CAPABILITIES
1. Search locations within Kenya.
2. Calculate driving routes and available alternatives.
3. Display a route on an interactive map.
4. Sample current weather at the origin, along the route and at the destination with Open-Meteo.
5. Provide API health, weather and traffic integration status.
6. Track the device position with the browser geolocation API. While tracking, the map marker follows the vehicle and the route is requested again from the live position once the vehicle has moved 200 m and at most once a minute. The position is used for that request only and is never stored.

## MACHINE LEARNING PIPELINE
Benchmark forecasting runs use METR-LA (Los Angeles) and PEMS-BAY (San Francisco Bay Area), CC BY 4.0, published on Zenodo (doi 10.5281/zenodo.5146275). These are research datasets for validating the pipeline. They are not Kenyan traffic data and must never be presented as such.

backend\.venv\Scripts\python.exe -m ml_training.run_baselines --dataset metr-la --download
backend\.venv\Scripts\python.exe -m ml_training.run_baselines --dataset metr-la --sensors 10 --horizons 1,3,6 --models persistence,historical-mean,ridge,random-forest,gradient-boosting --plots --register-db
backend\.venv\Scripts\python.exe -m ml_training.run_deep --dataset metr-la --sensors 10 --horizons 1,3,6
backend\.venv\Scripts\python.exe -m ml_training.run_stgcn --dataset metr-la --sensors 10 --horizons 1,3,6

Horizons are expressed in 5-minute steps (1 = 5 min, 3 = 15 min, 6 = 30 min). Models are compared on the same chronological splits, and every learned parameter is fitted on the training window only.
Outputs: data/metadata/<dataset>_dataset.json (provenance), data/metadata/experiments/*.json (metrics), data/metadata/figures/*.png (charts), ml_training/checkpoints/*.joblib (models, ignored by git).

## ROAD NETWORK DATA
Nairobi motorway, trunk, primary, secondary and tertiary roads are seeded from OpenStreetMap.
Attribution is required: (c) OpenStreetMap contributors, ODbL 1.0 (https://www.openstreetmap.org/copyright).

cd backend
.\.venv\Scripts\python.exe -m app.jobs.seed_road_segments

The raw Overpass response is cached in data/raw/osm/nairobi_roads.json; re-runs skip existing ways by OpenStreetMap id. Use --refresh to re-download.

Routes are matched to these segments by POST /api/v1/routes/segments, which buffers the route geodesically (default 40 m) and returns the roads it follows. Matching happens per request and route geometry is never stored.

## IMPORTANT DATA LIMITATIONS
OSRM route durations are routing estimates, not live traffic measurements.
Google Routes API durations are provider traffic-aware estimates, not TrafficMind predictions.
Open-Meteo provides real weather data sampled at a spatial grid, not at every road segment.
METR-LA and PEMS-BAY are United States research datasets, not Kenyan observations.
Benchmark speeds are recorded in miles per hour; the API converts them to km/h at the boundary, so prediction fields ending in _kmh are kilometres per hour.
A live Kenyan traffic provider has not yet been connected.
Traffic forecasting (gradient boosting, LSTM and STGCN), retrieval-augmented question answering over Kenyan road-safety documents, and address search are implemented and covered by tests; those models are validated on the benchmarks named above and never presented as Kenyan predictions. Computer vision remains a scaffold awaiting datasets.
Never present simulated or missing traffic data as real observations.

## API ENDPOINTS
GET  /api/v1/health
GET  /api/v1/weather
POST /api/v1/weather/route
POST /api/v1/routes/preview
POST /api/v1/routes/segments
GET  /api/v1/traffic/status
GET  /api/v1/places/autocomplete
GET  /api/v1/predictions/status?model={gradient-boosting|lstm|stgcn}
POST /api/v1/predictions/for-segments?model={gradient-boosting|lstm|stgcn}
GET  /api/v1/predictions/segments/{segment_id}?model={gradient-boosting|lstm|stgcn}
POST /api/v1/assistant/ask
GET  /api/v1/assistant/documents

## DEVELOPMENT PRINCIPLE
Build, test, document and commit each feature separately.
Do not commit API keys, passwords, private datasets or model credentials.