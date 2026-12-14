# System Architecture

React frontend communicates with the FastAPI backend.
FastAPI integrates with geocoding, routing, weather, database and future traffic providers.
PostgreSQL/PostGIS stores geographic and time-series observations.
Redis will support caching and background processing.
Machine learning forecasts road speeds from historical observations.
Computer vision estimates vehicle counts from approved camera feeds.
RAG retrieves verified transport knowledge for the LLM assistant.

## Backend layout
app/api contains versioned routers grouped by domain (health, weather, journeys, status).
app/services wraps external providers and reusable logic (Google Routes, Open-Meteo, geocoding).
app/core holds runtime settings; app/schemas holds request models; app/models holds the ORM schema.
The database schema is versioned with Alembic. app/models.py is the source of truth and every change needs a reviewed migration.

## Important separation
Observed traffic is not the same as predicted traffic.
Routing estimates are not live traffic.
LLM explanations must use verified backend results.