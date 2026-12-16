import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import OsmRouteMap from "./maps/OsmRouteMap";
import PlaceAutocomplete from "./components/PlaceAutocomplete";
import "./style.css";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

type Place = { name: string; latitude: number; longitude: number };
type RouteOption = { name?: string; distance_m: number; duration_s: number; geometry: { type: "LineString"; coordinates: [number, number][] } };
type RouteResponse = { provider?: "google" | "osrm"; origin: Place; destination: Place; routes: RouteOption[]; source: string; traffic_note: string };
type WeatherResponse = { current?: { temperature_2m?: number; precipitation?: number; wind_speed_10m?: number; relative_humidity_2m?: number; weather_code?: number }; source: string };
type RouteWeatherSample = { role: string; latitude: number; longitude: number; current: { temperature_2m?: number; precipitation?: number; wind_speed_10m?: number; relative_humidity_2m?: number; weather_code?: number }; precipitation_probability?: number | null };
type RouteWeatherResponse = {
  source: string;
  sample_count: number;
  samples: RouteWeatherSample[];
  summary: {
    temperature_c_min?: number | null;
    temperature_c_max?: number | null;
    temperature_c_avg?: number | null;
    precipitation_mm_max?: number | null;
    wind_speed_kmh_max?: number | null;
    humidity_percent_max?: number | null;
    precipitation_probability_max?: number | null;
    worst_weather_code?: number | null;
  };
};

type RouteSegmentsResponse = {
  matched: number;
  source: string;
  note: string;
  segments: {
    road_segment_id: number;
    road_name: string;
    road_type: string | null;
    road_class: string | null;
    overlap_km: number;
    segment_km: number;
    coverage: number;
  }[];
};

type PredictionStatus = {
  model_loaded: boolean;
  model_name: string | null;
  training_dataset: string | null;
  training_region: string | null;
  is_kenya_model: boolean;
  horizons_minutes: number[];
  message: string;
  available_models?: string[];
};

type SegmentPrediction = {
  horizon_minutes: number;
  predicted_speed_kmh: number;
  predicted_congestion: string;
  model_version: string;
  model_source: string;
  is_kenya_prediction: boolean;
  disclaimer: string;
};

type SegmentPredictionsResponse = {
  reference_time: string;
  is_kenya_prediction: boolean;
  disclaimer: string;
  segments: {
    road_segment_id: number;
    road_name: string;
    speed_limit_kmh: number | null;
    predictions: SegmentPrediction[];
  }[];
};

type StoredPrediction = {
  horizon_minutes: number;
  predicted_speed_kmh: number;
  predicted_congestion: string;
  model_version: string;
  prediction_timestamp: string;
};

type StoredPredictionsResponse = {
  road_segment_id: number;
  road_name: string;
  model: string | null;
  predictions: StoredPrediction[];
};

type AssistantSource = {
  id: number;
  document_name: string;
  document_source: string | null;
  publication_date: string | null;
  relevance_score: number;
};

type AssistantResponse = {
  question: string;
  answer: string;
  sources: AssistantSource[];
  retrieval_count: number;
  llm_used: boolean;
  disclaimer: string;
};

function weatherLabel(code?: number | null): string {
  if (code === undefined || code === null) return "Unknown conditions";
  if (code === 0) return "Clear sky";
  if (code <= 3) return "Partly cloudy";
  if (code <= 48) return "Fog";
  if (code <= 57) return "Drizzle";
  if (code <= 67) return "Rain";
  if (code <= 77) return "Snow";
  if (code <= 82) return "Rain showers";
  if (code <= 86) return "Snow showers";
  return "Thunderstorm";
}

function formatNumber(value?: number | null, unit = ""): string {
  return value === undefined || value === null ? "--" : `${value}${unit}`;
}

export default function App() {
  const [origin, setOrigin] = useState("Jomo Kenyatta International Airport, Nairobi");
  const [destination, setDestination] = useState("Westlands, Nairobi");
  const [route, setRoute] = useState<RouteResponse | null>(null);
  const [weather, setWeather] = useState<WeatherResponse | null>(null);
  const [routeWeather, setRouteWeather] = useState<RouteWeatherResponse | null>(null);
  const [routeSegments, setRouteSegments] = useState<RouteSegmentsResponse | null>(null);
  const [predictionStatus, setPredictionStatus] = useState<PredictionStatus | null>(null);
  const [segmentPredictions, setSegmentPredictions] = useState<SegmentPredictionsResponse | null>(null);
  const [selectedModel, setSelectedModel] = useState("gradient-boosting");
  const [lastSegmentIds, setLastSegmentIds] = useState<number[]>([]);
  const [storedBatch, setStoredBatch] = useState<StoredPredictionsResponse | null>(null);
  const [assistantQuestion, setAssistantQuestion] = useState("");
  const [assistantAnswer, setAssistantAnswer] = useState<AssistantResponse | null>(null);
  const [assistantBusy, setAssistantBusy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch(`${API_BASE}/api/v1/predictions/status?model=${encodeURIComponent(selectedModel)}`)
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        if (data) setPredictionStatus(data as PredictionStatus);
      })
      .catch(() => setPredictionStatus(null));
  }, [selectedModel]);

  useEffect(() => {
    if (lastSegmentIds.length === 0) return;
    fetch(`${API_BASE}/api/v1/predictions/for-segments?model=${encodeURIComponent(selectedModel)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ segment_ids: lastSegmentIds })
    })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        if (data) setSegmentPredictions(data as SegmentPredictionsResponse);
      })
      .catch(() => { /* ignore transient errors */ });
  }, [selectedModel, lastSegmentIds]);

  // Read back the persisted batch the batch job wrote for the first matched
  // segment, so the UI demonstrates the storage path and not just live inference.
  useEffect(() => {
    const segmentId = lastSegmentIds[0];
    if (segmentId === undefined) {
      setStoredBatch(null);
      return;
    }
    fetch(`${API_BASE}/api/v1/predictions/segments/${segmentId}?model=${encodeURIComponent(selectedModel)}`)
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => setStoredBatch(data as StoredPredictionsResponse | null))
      .catch(() => setStoredBatch(null));
  }, [selectedModel, lastSegmentIds]);

  async function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setRoute(null);
    setWeather(null);
    setRouteWeather(null);
    setRouteSegments(null);
    setSegmentPredictions(null);
    try {
      const response = await fetch(`${API_BASE}/api/v1/routes/preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ origin, destination })
      });
      const data = await response.json() as RouteResponse & { detail?: string };
      if (!response.ok) throw new Error(data.detail || "Route search failed.");
      setRoute(data);

      const geometry = data.routes[0]?.geometry.coordinates ?? [];
      let routeWeatherLoaded = false;
      if (geometry.length > 1) {
        const routeWeatherResponse = await fetch(`${API_BASE}/api/v1/weather/route`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ coordinates: geometry, samples: 3 })
        });
        if (routeWeatherResponse.ok) {
          setRouteWeather(await routeWeatherResponse.json() as RouteWeatherResponse);
          routeWeatherLoaded = true;
        }
      }
      if (!routeWeatherLoaded) {
        const weatherResponse = await fetch(`${API_BASE}/api/v1/weather?latitude=${data.origin.latitude}&longitude=${data.origin.longitude}`);
        if (weatherResponse.ok) setWeather(await weatherResponse.json() as WeatherResponse);
      }
      if (geometry.length > 1) {
        const segmentsResponse = await fetch(`${API_BASE}/api/v1/routes/segments`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ coordinates: geometry })
        });
        if (segmentsResponse.ok) {
          const segmentsData = await segmentsResponse.json() as RouteSegmentsResponse;
          setRouteSegments(segmentsData);
          const segmentIds = segmentsData.segments.map((segment) => segment.road_segment_id);
          setLastSegmentIds(segmentIds);
          if (segmentIds.length > 0) {
            const predictionsResponse = await fetch(`${API_BASE}/api/v1/predictions/for-segments?model=${encodeURIComponent(selectedModel)}`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ segment_ids: segmentIds })
            });
            if (predictionsResponse.ok) {
              setSegmentPredictions(await predictionsResponse.json() as SegmentPredictionsResponse);
            }
          }
        }
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "An unexpected error occurred.");
    } finally {
      setBusy(false);
    }
  }

  async function handleAskAssistant(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!assistantQuestion.trim()) return;
    setAssistantBusy(true);
    setAssistantAnswer(null);
    try {
      const response = await fetch(`${API_BASE}/api/v1/assistant/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: assistantQuestion })
      });
      if (response.ok) {
        setAssistantAnswer(await response.json() as AssistantResponse);
      }
    } catch {
      // ignore network errors in the assistant panel
    } finally {
      setAssistantBusy(false);
    }
  }

  const selectedRoute = route?.routes[0];
  return (
    <div className="app-shell">
      <header className="topbar">
        <img className="brand-logo" src="/brand/trafficmind-mark.svg" alt="TrafficMind AI logo" />
        <div className="brand-copy"><p className="eyebrow">KENYA SMART MOBILITY</p><h1>TrafficMind <span>AI</span></h1><p className="brand-tagline">See the road ahead.</p></div>
        <div className="status-pill">DEVELOPMENT MVP</div>
      </header>
      <main className="dashboard">
        <section className="panel search-panel">
          <p className="eyebrow">JOURNEY PLANNER</p>
          <h2>Plan your journey</h2>
          <p className="muted">Search for driving routes anywhere in Kenya.</p>
          <form onSubmit={handleSearch}>
            <PlaceAutocomplete
              label="Starting point"
              value={origin}
              placeholder="Nairobi CBD"
              onChange={setOrigin}
            />
            <PlaceAutocomplete
              label="Destination"
              value={destination}
              placeholder="Westlands, Nairobi"
              onChange={setDestination}
            />
            <button type="submit" disabled={busy}>{busy ? "Analyzing journey..." : "Analyze my journey"}</button>
          </form>
          {error && <div className="error-message">{error}</div>}
          <div className="data-status">
            <p className="eyebrow">DATA CONNECTIONS</p>
            <div className="status-row"><span>Map tiles</span><strong className="connected">OpenStreetMap</strong></div>
            <div className="status-row"><span>Address search</span><strong className="connected">Photon (OSM)</strong></div>
            <div className="status-row"><span>Routing</span><strong className="connected">{route?.provider === "google" ? "Google Routes" : "OSRM (open)"}</strong></div>
            <div className="status-row"><span>Weather API</span><strong className="connected">Available</strong></div>
            <div className="status-row"><span>ML prediction</span><strong className={predictionStatus?.model_loaded ? "connected" : "pending"}>{predictionStatus?.model_loaded ? `${predictionStatus.model_name} (benchmark demo)` : "Not trained"}</strong></div>
            <div className="status-row"><span>Computer vision</span><strong className="pending">Not configured</strong></div>
          </div>
          <div className="assistant-panel">
            <p className="eyebrow">KNOWLEDGE ASSISTANT</p>
            <p className="muted">Ask about Kenyan traffic rules and road safety. Answers are grounded in the local knowledge base.</p>
            <form onSubmit={handleAskAssistant}>
              <input value={assistantQuestion} onChange={(event) => setAssistantQuestion(event.target.value)} placeholder="e.g. What is the speed limit on the Expressway?" />
              <button type="submit" disabled={assistantBusy}>{assistantBusy ? "Searching..." : "Ask"}</button>
            </form>
            {assistantAnswer && (
              <div className="assistant-answer">
                <p className="assistant-question">Q: {assistantAnswer.question}</p>
                <p className="assistant-response">{assistantAnswer.answer}</p>
                {assistantAnswer.sources.length > 0 && (
                  <div className="assistant-sources">
                    <p className="eyebrow">SOURCES</p>
                    {assistantAnswer.sources.map((source) => (
                      <div className="source-row" key={source.id}>
                        <span>{source.document_name}</span>
                        <small>{(source.relevance_score * 100).toFixed(0)}% match</small>
                      </div>
                    ))}
                  </div>
                )}
                <p className="map-disclaimer">{assistantAnswer.disclaimer}</p>
              </div>
            )}
          </div>
        </section>
        <section className="panel map-panel">
          <div className="map-heading"><div><p className="eyebrow">KENYA ROAD NETWORK</p><h2>OpenStreetMap route view</h2></div><span className="map-tag">NAIROBI PILOT</span></div>
          <OsmRouteMap
            origin={route?.origin ?? null}
            destination={route?.destination ?? null}
            routeCoordinates={selectedRoute?.geometry.coordinates ?? null}
          />
          <p className="map-disclaimer">Base map tiles and road geometry come from OpenStreetMap (ODbL). Durations come from the OSRM demo routing service, with no live traffic feed. OpenStreetMap content is never stored as training data.</p>
        </section>
        <section className="panel results-panel">
          <p className="eyebrow">JOURNEY INTELLIGENCE</p>
          <h2>Journey analysis</h2>
          {selectedRoute ? (
            <div className="result-highlight">
              <span>Estimated route duration</span>
              <strong>{Math.round(selectedRoute.duration_s / 60)} min</strong>
              <small>{selectedRoute.name ? `${selectedRoute.name} · ` : ""}{(selectedRoute.distance_m / 1000).toFixed(1)} km distance</small>
            </div>
          ) : <p className="muted">Enter your starting point and destination to calculate a route.</p>}
          <div className="metric-grid">
            {routeWeather ? (
              <>
                <div className="metric"><span>Temperature (journey avg)</span><strong>{formatNumber(routeWeather.summary.temperature_c_avg, " °C")}</strong></div>
                <div className="metric"><span>Rain probability (max)</span><strong>{formatNumber(routeWeather.summary.precipitation_probability_max, " %")}</strong></div>
                <div className="metric"><span>Rainfall (max)</span><strong>{formatNumber(routeWeather.summary.precipitation_mm_max, " mm")}</strong></div>
                <div className="metric"><span>Wind speed (max)</span><strong>{formatNumber(routeWeather.summary.wind_speed_kmh_max, " km/h")}</strong></div>
              </>
            ) : (
              <>
                <div className="metric"><span>Temperature</span><strong>{weather?.current?.temperature_2m ?? "--"}{weather?.current?.temperature_2m !== undefined ? " °C" : ""}</strong></div>
                <div className="metric"><span>Rainfall</span><strong>{weather?.current?.precipitation ?? "--"}{weather?.current?.precipitation !== undefined ? " mm" : ""}</strong></div>
                <div className="metric"><span>Wind speed</span><strong>{weather?.current?.wind_speed_10m ?? "--"}{weather?.current?.wind_speed_10m !== undefined ? " km/h" : ""}</strong></div>
                <div className="metric"><span>Humidity</span><strong>{weather?.current?.relative_humidity_2m ?? "--"}{weather?.current?.relative_humidity_2m !== undefined ? " %" : ""}</strong></div>
              </>
            )}
          </div>
          {routeWeather && (
            <div className="weather-route">
              <p className="eyebrow">WEATHER ALONG THE ROUTE</p>
              <div className="sample-list">
                {routeWeather.samples.map((sample) => (
                  <div className="sample-row" key={`${sample.latitude.toFixed(4)}-${sample.longitude.toFixed(4)}`}>
                    <span>{sample.role}</span>
                    <strong>{formatNumber(sample.current.temperature_2m, " °C")}</strong>
                    <small>
                      {weatherLabel(sample.current.weather_code)} · {formatNumber(sample.current.precipitation, " mm")}
                      {sample.precipitation_probability !== null && sample.precipitation_probability !== undefined ? ` · ${sample.precipitation_probability}% chance` : ""}
                    </small>
                  </div>
                ))}
              </div>
              <p className="map-disclaimer">Sampled with Open-Meteo at {routeWeather.sample_count} evenly spaced points along the route geometry.</p>
            </div>
          )}
          {routeSegments && routeSegments.segments.length > 0 && (
            <div className="road-route">
              <p className="eyebrow">ROADS ON THIS ROUTE</p>
              <div className="sample-list">
                {routeSegments.segments.slice(0, 6).map((segment) => (
                  <div className="sample-row" key={segment.road_segment_id}>
                    <span>{(segment.road_type || "road").toUpperCase()}</span>
                    <strong>{segment.road_name}</strong>
                    <small>
                      {segment.overlap_km.toFixed(2)} km matched · {Math.round(segment.coverage * 100)}% of the segment
                    </small>
                  </div>
                ))}
              </div>
              <p className="map-disclaimer">Matched against OpenStreetMap road segments within a 40 m buffer. Route geometry is not stored.</p>
            </div>
          )}
          {segmentPredictions && segmentPredictions.segments.length > 0 && (
            <div className="road-route">
              <div className="predictions-header">
                <p className="eyebrow">PREDICTED SPEEDS <span className="demo-tag">BENCHMARK DEMO</span></p>
                {predictionStatus?.available_models && predictionStatus.available_models.length > 1 && (
                  <select
                    className="model-select"
                    value={selectedModel}
                    onChange={(event) => setSelectedModel(event.target.value)}
                  >
                    {predictionStatus.available_models.map((model) => (
                      <option key={model} value={model}>{model}</option>
                    ))}
                  </select>
                )}
              </div>
              <div className="sample-list">
                {segmentPredictions.segments.slice(0, 6).map((segment) => (
                  <div className="sample-row" key={`pred-${segment.road_segment_id}`}>
                    <span>{segment.road_name}</span>
                    <strong>
                      {segment.predictions.map((pred) => `${pred.horizon_minutes}m: ${pred.predicted_speed_kmh.toFixed(0)} km/h`).join(" · ")}
                    </strong>
                    <small>
                      {segment.predictions.map((pred) => pred.predicted_congestion.replace("_", " ")).join(" · ")}
                    </small>
                  </div>
                ))}
              </div>
              {storedBatch && storedBatch.predictions.length > 0 && (
                <div className="stored-batch">
                  <p className="eyebrow">PERSISTED BATCH <span className="demo-tag">TRAFFIC_PREDICTIONS</span></p>
                  <div className="sample-row">
                    <span>{storedBatch.road_name}</span>
                    <strong>
                      {storedBatch.predictions
                        .map((pred) => `${pred.horizon_minutes}m: ${pred.predicted_speed_kmh.toFixed(0)} km/h`)
                        .join(" · ")}
                    </strong>
                    <small>
                      model {storedBatch.model ?? "newest"} · written{" "}
                      {new Date(storedBatch.predictions[0].prediction_timestamp).toLocaleString()}
                    </small>
                  </div>
                </div>
              )}
              <p className="map-disclaimer">{segmentPredictions.disclaimer}</p>
            </div>
          )}
          {route && <div className="notice"><strong>Routing data limitation</strong><p>{route.traffic_note}</p><small>{routeWeather ? "Journey weather is sampled along the route with Open-Meteo, not measured at every road segment." : "Weather shown is measured at the journey origin only."}</small></div>}
          <div className="notice"><strong>Next development milestone</strong><p>Connect a licensed Kenyan traffic source so forecasts can be trained on Kenyan observations. Forecasting models are validated on public benchmark data only and are not served as Kenya predictions.</p></div>
        </section>
      </main>
      <footer>
        TRAFFICMIND AI KENYA · INTELLIGENT MOBILITY · BUILT FOR KENYA
        <span className="footer-attribution">
          Road network data © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors</a> (ODbL)
        </span>
      </footer>
    </div>
  );
}
