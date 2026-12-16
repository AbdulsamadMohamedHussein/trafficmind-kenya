# System Architecture

React frontend communicates with the FastAPI backend.
FastAPI integrates with geocoding, routing, weather, database and future traffic providers.
PostgreSQL/PostGIS stores geographic and time-series observations.
Redis will support caching and background processing.
Machine learning forecasts road speeds from historical observations.
Computer vision estimates vehicle counts from approved camera feeds.
RAG retrieves verified transport knowledge for the LLM assistant.

## Backend layout
app/api contains the routers grouped by domain: health, weather, journeys, status, places, predictions and assistant.
app/services wraps external providers and reusable logic (Google Routes, Open-Meteo, geocoding, road matching, prediction, knowledge retrieval, embeddings).
app/ml and app/cv hold scaffolds for future Kenyan models and computer vision; neither is wired into an endpoint yet, and app/services/prediction.py is what actually serves forecasts.
app/jobs holds the batch jobs: road-segment seeding, knowledge-base seeding, prediction snapshots and weather collection.
app/core holds runtime settings; app/schemas holds request models; app/models holds the ORM schema.
The database schema is versioned with Alembic. app/models.py is the source of truth and every change needs a reviewed migration.

## Prediction boundary
Forecasting checkpoints are trained on METR-LA, a US freeway dataset recorded in miles per hour. The service converts km/h input to mph before inference and the output back to km/h, so every API field named ``*_kmh`` really is km/h.
No Kenyan traffic model exists yet, so every response carries ``is_kenya_prediction: false`` and a disclaimer, and stored rows are tagged with a benchmark model version such as ``metr-la-stgcn-h5``.

## Important separation
Observed traffic is not the same as predicted traffic.
Routing estimates are not live traffic.
LLM explanations must use verified backend results.