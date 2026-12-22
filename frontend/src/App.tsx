import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import type { CongestionLevel, SegmentColour } from "./maps/OsmRouteMap";
import PlaceAutocomplete from "./components/PlaceAutocomplete";
import VisionPanel from "./components/VisionPanel";
import "./style.css";

// The mapping library is the heaviest dependency in the app and the map sits
// below the fold, so it is loaded as its own chunk instead of blocking the
// panels that answer the user's search.
const OsmRouteMap = lazy(() => import("./maps/OsmRouteMap"));

// The API runs on port 8000 beside the dev server. Following the page's own
// hostname keeps 127.0.0.1 pages talking to 127.0.0.1 and stops "localhost"
// pointing at a different machine when the page is opened from one.
function resolveApiBase(): string {
  const configured = import.meta.env.VITE_API_BASE_URL;
  if (configured) return configured;
  if (typeof window === "undefined") return "http://localhost:8000";
  return `${window.location.protocol}//${window.location.hostname}:8000`;
}

const API_BASE = resolveApiBase();

type Place = { name: string; latitude: number; longitude: number };
type RouteStep = { name: string; maneuver: string; modifier?: string | null; distance_m: number };
type RouteOption = { name?: string; distance_m: number; duration_s: number; geometry: { type: "LineString"; coordinates: [number, number][] }; steps?: RouteStep[] };
type RouteResponse = { provider?: "google" | "osrm"; origin: Place; destination: Place; routes: RouteOption[]; source: string; traffic_note: string };
type WeatherResponse = { current?: { temperature_2m?: number; precipitation?: number; wind_speed_10m?: number; relative_humidity_2m?: number; weather_code?: number }; source: string };
type AirQualityResponse = {
  observed_at: string;
  us_aqi: number | null;
  band: string;
  pm2_5: number | null;
  pm10: number | null;
  source: string;
  note: string;
};
type DaylightResponse = {
  date: string | null;
  sunrise: string;
  sunset: string;
  source: string;
  note: string;
};
type RainOutlookResponse = {
  hours: { time: string; probability: number | null; precipitation_mm: number | null; temperature_c: number | null }[];
  source: string;
  note: string;
};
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
    /** Drawable parts of the segment as [longitude, latitude] pairs. */
    geometry: [number, number][][];
  }[];
};

type LiveFlowSegment = {
  road_segment_id: number;
  road_name: string;
  current_speed_kmh: number;
  free_flow_speed_kmh: number;
  congestion: CongestionLevel;
  road_closure: boolean;
  confidence: number | null;
  provider: string;
};

type LiveFlowResponse = {
  is_live_traffic: boolean;
  provider: string;
  observed_at: string;
  note: string;
  segments: LiveFlowSegment[];
};

type TrafficHistoryRow = {
  road_segment_id: number;
  observed_at: string;
  average_speed_kmh: number | null;
  congestion_level: string | null;
  quality_flag: string | null;
  data_source: string | null;
};

type IncidentItem = {
  category: string;
  group: "accident" | "jam" | "roadworks" | "lane_closed" | "closure" | "other";
  description: string;
  from: string | null;
  to: string | null;
  road_numbers: string[];
  delay_minutes: number;
  length_m: number;
  magnitude: "unknown" | "minor" | "moderate" | "major";
  latitude: number;
  longitude: number;
  /** Metres from the chosen route; only present when a route was sent. */
  distance_m?: number;
};

type IncidentsResponse = {
  provider: string;
  observed_at: string;
  mode: "route" | "city";
  radius_m: number | null;
  total_in_area: number;
  counts: Record<string, number>;
  matched: number | null;
  incidents: IncidentItem[];
  note: string;
};

type TrafficHistoryResponse = {
  count: number;
  window_hours: number;
  note: string;
  observations: TrafficHistoryRow[];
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

type KenyaReadiness = {
  ready_for_training: boolean;
  missing: string[];
  observations: number;
  roads: number;
  days: number;
  hours_of_day: number;
  thresholds: { observations: number; roads: number; days: number; hours_of_day: number };
  source: string;
  note: string;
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

/**
 * Questions that map to documents actually stored in the knowledge base, so a
 * first click demonstrates the retrieval instead of returning nothing.
 */
const ASSISTANT_EXAMPLES = [
  "What is the speed limit on the Nairobi Expressway?",
  "What are the penalties for drink driving in Kenya?",
  "Which Nairobi roads are worst at rush hour?"
];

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

/** Distances read like road signs: metres below a kilometre, kilometres above. */
function stepDistance(metres: number): string {
  return metres >= 1000 ? `${(metres / 1000).toFixed(1)} km` : `${Math.round(metres)} m`;
}

/**
 * Turn OSRM's maneuver fields into a sentence a driver can act on. Unfamiliar
 * maneuver types fall through to a plain "continue" rather than breaking.
 */
function stepInstruction(step: RouteStep): string {
  const road = step.name ? ` onto ${step.name}` : "";
  const modifier = step.modifier ?? "";
  switch (step.maneuver) {
    case "depart":
      return step.name ? `Start on ${step.name}` : "Start your journey";
    case "arrive":
      return "Arrive at your destination";
    case "turn":
      return `Turn ${modifier}${road}`;
    case "continue":
      return `Continue ${modifier || "straight"}`;
    case "merge":
      return `Merge ${modifier}${road}`;
    case "on ramp":
      return `Take the ramp ${modifier}${road}`;
    case "off ramp":
      return `Take the exit ${modifier}${road}`;
    case "fork":
      return `Keep ${modifier || "straight"} at the fork`;
    case "end of road":
      return `At the end of the road, turn ${modifier}${road}`;
    case "roundabout":
    case "rotary":
    case "roundabout turn":
      return `Enter the roundabout${road}`;
    case "exit roundabout":
    case "exit rotary":
      return `Leave the roundabout${road}`;
    case "new name":
      return step.name ? `Continue onto ${step.name}` : "Continue";
    default:
      return modifier ? `Continue ${modifier}` : "Continue";
  }
}

/** Kenya keeps East Africa Time (UTC+3, no daylight saving) all year. */
const EAST_AFRICA_TIME_ZONE = "Africa/Nairobi";

/**
 * Clock time the journey would finish if it started now, shown in Kenyan time
 * rather than the viewer's timezone. The duration itself is a routing estimate.
 */
function arrivalTimeLabel(durationSeconds: number): string {
  const arrival = new Date(Date.now() + durationSeconds * 1000);
  return clockLabel(eatMinutesOfDay(arrival));
}

/** Clock time in EAT from a provider timestamp, falling back to now if unparseable. */
function eatClock(stamp?: string | null): string {
  const parsed = stamp ? new Date(stamp) : new Date();
  const date = Number.isNaN(parsed.getTime()) ? new Date() : parsed;
  return clockLabel(eatMinutesOfDay(date));
}

/** Minutes since midnight in Kenyan time, used by the arrival planner. */
function eatMinutesOfDay(date: Date): number {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: EAST_AFRICA_TIME_ZONE,
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    hourCycle: "h23"
  }).formatToParts(date);
  const hour = Number(parts.find((part) => part.type === "hour")?.value ?? 0);
  const minute = Number(parts.find((part) => part.type === "minute")?.value ?? 0);
  return hour * 60 + minute;
}

/** Minutes rendered as a 24-hour clock, wrapping past midnight. */
function clockLabel(minutes: number): string {
  const normalised = ((Math.round(minutes) % 1440) + 1440) % 1440;
  return `${String(Math.floor(normalised / 60)).padStart(2, "0")}:${String(normalised % 60).padStart(2, "0")}`;
}

/** Minutes since midnight parsed from an ISO stamp such as 2026-12-19T18:41. */
function clockMinutes(value: string): number | null {
  const match = /T(\d{2}):(\d{2})/.exec(value);
  if (!match) return null;
  return Number(match[1]) * 60 + Number(match[2]);
}

/** Current hour in Kenyan time as "2026-12-19T15", for filtering forecast rows. */
function eastAfricaHourStamp(date = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: EAST_AFRICA_TIME_ZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    hourCycle: "h23"
  }).formatToParts(date);
  const value = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
  return `${value("year")}-${value("month")}-${value("day")}T${value("hour")}`;
}

type LivePosition = { latitude: number; longitude: number };

/** Great-circle distance in kilometres, used to decide when the car has moved far enough. */
function distanceKm(from: LivePosition, to: LivePosition): number {
  const earthRadiusKm = 6371.0088;
  const toRadians = (value: number) => (value * Math.PI) / 180;
  const deltaLat = toRadians(to.latitude - from.latitude);
  const deltaLon = toRadians(to.longitude - from.longitude);
  const h =
    Math.sin(deltaLat / 2) ** 2 +
    Math.cos(toRadians(from.latitude)) * Math.cos(toRadians(to.latitude)) * Math.sin(deltaLon / 2) ** 2;
  return 2 * earthRadiusKm * Math.asin(Math.sqrt(h));
}

/** Re-route only after the vehicle has moved this far... */
const REROUTE_DISTANCE_KM = 0.2;
/** ...and at most this often, so a fast drive cannot flood the routing provider. */
const REROUTE_INTERVAL_MS = 60_000;

/** Kilometres in one degree of latitude, used by the flat distance calculation. */
const KM_PER_DEGREE_LAT = 110.574;

/**
 * Distance in kilometres from a place to the route line, approximated in a flat
 * frame. Good enough to answer "is this hospital actually on my way?", where a
 * few tens of metres change nothing.
 */
function distanceToRouteKm(latitude: number, longitude: number, line: [number, number][]): number {
  const kmPerDegreeLon = 111.32 * Math.cos((latitude * Math.PI) / 180);
  let best = Number.POSITIVE_INFINITY;
  for (let index = 1; index < line.length; index += 1) {
    const [startLon, startLat] = line[index - 1];
    const [endLon, endLat] = line[index];
    const pointX = (longitude - startLon) * kmPerDegreeLon;
    const pointY = (latitude - startLat) * KM_PER_DEGREE_LAT;
    const edgeX = (endLon - startLon) * kmPerDegreeLon;
    const edgeY = (endLat - startLat) * KM_PER_DEGREE_LAT;
    const edgeLength = edgeX * edgeX + edgeY * edgeY;
    const along = edgeLength === 0 ? 0 : Math.max(0, Math.min(1, (pointX * edgeX + pointY * edgeY) / edgeLength));
    const dx = pointX - along * edgeX;
    const dy = pointY - along * edgeY;
    best = Math.min(best, Math.hypot(dx, dy));
  }
  return best;
}

const ESSENTIAL_LABEL: Record<string, string> = {
  police: "Police station",
  hospital: "Hospital",
  embassy: "Embassy"
};

/** Calendar and GPX exports need the text escaped for their own formats. */
function escapeCalendarText(value: string): string {
  return value.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\n/g, "\\n");
}

function escapeXmlText(value: string): string {
  return value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

/** UTC stamp in the form the calendar standard requires: 20261218T093000Z. */
function calendarStamp(date: Date): string {
  return `${date.toISOString().replace(/[-:]/g, "").split(".")[0]}Z`;
}

function saverFile(filename: string, content: string, type: string): void {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/**
 * A calendar entry for the trip: leave now, arrive at the estimated time. The
 * duration is the router's estimate, which is what a calendar can honestly say.
 */
function journeyCalendar(
  destinationLabel: string,
  durationSeconds: number,
  description: string,
  startDate: Date = new Date()
): string {
  const start = startDate;
  const end = new Date(start.getTime() + durationSeconds * 1000);
  return [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//TrafficMind Kenya//Journey//EN",
    "CALSCALE:GREGORIAN",
    "BEGIN:VEVENT",
    `UID:${Date.now()}@trafficmind.ke`,
    `DTSTAMP:${calendarStamp(new Date())}`,
    `DTSTART:${calendarStamp(start)}`,
    `DTEND:${calendarStamp(end)}`,
    `SUMMARY:${escapeCalendarText(`Drive to ${destinationLabel}`)}`,
    `LOCATION:${escapeCalendarText(destinationLabel)}`,
    `DESCRIPTION:${escapeCalendarText(description)}`,
    "END:VEVENT",
    "END:VCALENDAR",
    ""
  ].join("\r\n");
}

/** A bare GPX track: the route line only, no invented waypoints or timings. */
function journeyGpx(name: string, coordinates: [number, number][]): string {
  const points = coordinates
    .map(([longitude, latitude]) => `<trkpt lat="${latitude}" lon="${longitude}"></trkpt>`)
    .join("");
  return (
    '<?xml version="1.0" encoding="UTF-8"?>' +
    '<gpx version="1.1" creator="TrafficMind Kenya" xmlns="http://www.topografix.com/GPX/1/1">' +
    `<trk><name>${escapeXmlText(name)}</name><trkseg>${points}</trkseg></trk></gpx>`
  );
}

/** Placeholder rows shown while a section's data is still in flight. */function SkeletonRows({ rows = 3 }: { rows?: number }) {
  return (
    <div className="sample-list" aria-hidden="true">
      {Array.from({ length: rows }, (_, index) => (
        <div className="sample-row skeleton-row" key={index}>
          <span className="skeleton skeleton-line" />
          <span className="skeleton skeleton-pill" />
        </div>
      ))}
    </div>
  );
}

/** Placeholder tiles so the weather grid never shows bare "--" while loading. */
function SkeletonMetrics() {
  return (
    <div className="metric-grid" aria-hidden="true">
      {[0, 1, 2, 3].map((index) => (
        <div className="metric" key={index}>
          <span className="skeleton skeleton-label" />
          <strong className="skeleton skeleton-value" />
        </div>
      ))}
    </div>
  );
}

/** Journey values carried in the URL, so a trip can be shared or reloaded. */
type JourneyValues = { origin: string; destination: string; stops?: string[] };

function readJourneyFromUrl(): JourneyValues | null {
  const params = new URLSearchParams(window.location.search);
  const origin = params.get("from")?.trim() ?? "";
  const destination = params.get("to")?.trim() ?? "";
  // Each stop is its own `via` parameter, so a place name containing commas or
  // an ampersand survives the round trip through the link.
  const stops = params.getAll("via").map((stop) => stop.trim()).filter(Boolean);
  return origin && destination ? { origin, destination, stops } : null;
}

/** Recent journeys live only in this browser, so nothing personal leaves the device. */
const RECENT_JOURNEYS_KEY = "trafficmind.recentJourneys";
/** Matches the backend's cap, so the form cannot build a request it would reject. */
const MAX_STOPS = 3;
const RECENT_JOURNEYS_MAX = 6;

function readRecentJourneys(): JourneyValues[] {
  try {
    const parsed = JSON.parse(window.localStorage.getItem(RECENT_JOURNEYS_KEY) ?? "[]") as JourneyValues[];
    return Array.isArray(parsed)
      ? parsed.filter((item) => item?.origin && item?.destination).slice(0, RECENT_JOURNEYS_MAX)
      : [];
  } catch {
    return [];
  }
}

/** Newest first, duplicates collapsed; storage failure just means no history. */
function saveRecentJourney(journey: JourneyValues): JourneyValues[] {  const next = [
    journey,
    ...readRecentJourneys().filter(
      (item) =>
        item.origin !== journey.origin ||
        item.destination !== journey.destination ||
        (item.stops ?? []).join("|") !== (journey.stops ?? []).join("|")
    )
  ].slice(0, RECENT_JOURNEYS_MAX);
  try {
    window.localStorage.setItem(RECENT_JOURNEYS_KEY, JSON.stringify(next));
  } catch {
    // Private browsing or a full quota: the session still works without history.
  }
  return next;
}

/** Two fixed shortcuts, so a daily commute is one click instead of two searches. */
type SavedPlaces = { home?: JourneyValues; work?: JourneyValues };
const SAVED_PLACES_KEY = "trafficmind.savedPlaces";

function readSavedPlaces(): SavedPlaces {
  try {
    const parsed = JSON.parse(window.localStorage.getItem(SAVED_PLACES_KEY) ?? "{}") as SavedPlaces;
    if (!parsed || typeof parsed !== "object") return {};
    const keep = (value?: JourneyValues) =>
      value?.origin && value?.destination ? value : undefined;
    return { home: keep(parsed.home), work: keep(parsed.work) };
  } catch {
    return {};
  }
}

function writeSavedPlaces(next: SavedPlaces): SavedPlaces {
  try {
    window.localStorage.setItem(SAVED_PLACES_KEY, JSON.stringify(next));
  } catch {
    // Storage failure only costs the shortcut, not the trip.
  }
  return next;
}

/**
 * Fuel cost uses EPRA's published maximum retail prices for the current review
 * cycle, so the price per litre is a real regulated cap rather than a guess.
 * Consumption stays a stated planning assumption, not a measurement.
 */
const FUEL_LITRES_PER_100KM = 8;
const EPRA_PRICE_PERIOD = "15 December 2026 – 14 January 2027";
const EPRA_FUEL_PRICES: Record<string, { petrol: number; diesel: number }> = {
  Nairobi: { petrol: 223.96, diesel: 224.76 },
  Mombasa: { petrol: 220.81, diesel: 221.61 },
  Kisumu: { petrol: 223.51, diesel: 224.71 },
  Nakuru: { petrol: 222.73, diesel: 223.93 },
  Garissa: { petrol: 230.33, diesel: 231.13 },
  Mandera: { petrol: 244.62, diesel: 245.41 }
};
type FuelType = "petrol" | "diesel";

/**
 * Tailpipe CO2 per litre of fuel, the standard planning factors used for
 * combustion emissions. Like the consumption figure, this is an assumption
 * applied to the router's distance, not a measurement of this car.
 */
const CO2_KG_PER_LITRE: Record<FuelType, number> = { petrol: 2.31, diesel: 2.68 };

/** Provider incident groups, worded the way a Nairobi driver would say them. */
const INCIDENT_GROUP_LABELS: Record<string, string> = {
  accident: "Accidents",
  jam: "Queuing traffic",
  roadworks: "Road works",
  lane_closed: "Lane closed",
  closure: "Roads closed",
  other: "Other"
};

export default function App() {
  const initialJourney = useRef(readJourneyFromUrl());
  const [origin, setOrigin] = useState(initialJourney.current?.origin ?? "Jomo Kenyatta International Airport, Nairobi");
  const [destination, setDestination] = useState(initialJourney.current?.destination ?? "Westlands, Nairobi");
  // Stops sit between origin and destination; a journey with none behaves
  // exactly as before.
  const [stops, setStops] = useState<string[]>(initialJourney.current?.stops ?? []);
  const [route, setRoute] = useState<RouteResponse | null>(null);
  const [weather, setWeather] = useState<WeatherResponse | null>(null);
  const [airQuality, setAirQuality] = useState<AirQualityResponse | null>(null);
  const [daylight, setDaylight] = useState<DaylightResponse | null>(null);
  const [rainOutlook, setRainOutlook] = useState<RainOutlookResponse | null>(null);
  const [routeWeather, setRouteWeather] = useState<RouteWeatherResponse | null>(null);
  const [routeSegments, setRouteSegments] = useState<RouteSegmentsResponse | null>(null);
  const [liveFlow, setLiveFlow] = useState<LiveFlowResponse | null>(null);
  /** Readings the collection job has stored for this route in the last day. */
  const [trafficHistory, setTrafficHistory] = useState<TrafficHistoryResponse | null>(null);
  /** TomTom incidents within a short walk of the chosen route. */
  const [incidents, setIncidents] = useState<IncidentsResponse | null>(null);
  const [flowMessage, setFlowMessage] = useState("");
  const [selectedRouteIndex, setSelectedRouteIndex] = useState(0);
  /** A mapped place with its distance from the chosen route. */
  type EssentialPlace = { id: number; name: string | null; category: string; km: number };
  /** Police stations, hospitals and embassies close to the chosen route. */
  const [routeEssentials, setRouteEssentials] = useState<EssentialPlace[]>([]);
  /** Schools near the line, kept separate so they never crowd the essentials. */
  const [routeSchools, setRouteSchools] = useState<EssentialPlace[]>([]);
  /** Nearest mapped police station and hospital anywhere in the route's box. */
  const [emergencyPlaces, setEmergencyPlaces] = useState<{
    police: EssentialPlace | null;
    hospital: EssentialPlace | null;
  }>({ police: null, hospital: null });
  /** Nearest mapped help to the device's live position, when tracking is on. */
  const [nearbyNow, setNearbyNow] = useState<{
    police: { name: string | null; km: number } | null;
    hospital: { name: string | null; km: number } | null;
  }>({ police: null, hospital: null });
  const [detailsBusy, setDetailsBusy] = useState(false);
  const [linkCopied, setLinkCopied] = useState(false);
  const [summaryCopied, setSummaryCopied] = useState(false);
  const [directionsCopied, setDirectionsCopied] = useState(false);
  /** Which EPRA price row the fuel estimate uses. */
  const [fuelType, setFuelType] = useState<FuelType>("petrol");
  const [fuelTown, setFuelTown] = useState("Nairobi");
  /** Target arrival clock time ("07:30") used by the arrival planner. */
  const [arrivalTarget, setArrivalTarget] = useState("");
  /** Ticking clock, so leave-by advice and the traffic reading's age stay current. */
  const [nowTick, setNowTick] = useState(() => Date.now());
  const [flowRefreshing, setFlowRefreshing] = useState(false);
  const [recentJourneys, setRecentJourneys] = useState<JourneyValues[]>(readRecentJourneys);
  const [savedPlaces, setSavedPlaces] = useState<SavedPlaces>(readSavedPlaces);
  /** Which of the key-free basemap styles the map is drawn with. */
  const [mapStyle, setMapStyle] = useState<"liberty" | "bright" | "positron">(() => {
    const saved = window.localStorage.getItem("trafficmind.mapStyle");
    return saved === "bright" || saved === "positron" ? saved : "liberty";
  });
  // Only used on phones, where the results panel is split into three screens.
  const [resultsTab, setResultsTab] = useState<"overview" | "roads" | "forecast">("overview");
  const resultsRef = useRef<HTMLElement | null>(null);
  const [predictionStatus, setPredictionStatus] = useState<PredictionStatus | null>(null);
  const [kenyaReadiness, setKenyaReadiness] = useState<KenyaReadiness | null>(null);
  const [segmentPredictions, setSegmentPredictions] = useState<SegmentPredictionsResponse | null>(null);
  const [selectedModel, setSelectedModel] = useState("gradient-boosting");
  const [lastSegmentIds, setLastSegmentIds] = useState<number[]>([]);
  const [storedBatch, setStoredBatch] = useState<StoredPredictionsResponse | null>(null);
  const [assistantQuestion, setAssistantQuestion] = useState("");
  const [assistantAnswer, setAssistantAnswer] = useState<AssistantResponse | null>(null);
  const [assistantError, setAssistantError] = useState("");
  const [assistantBusy, setAssistantBusy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [tracking, setTracking] = useState(false);
  const [currentPosition, setCurrentPosition] = useState<LivePosition | null>(null);
  const [geoError, setGeoError] = useState("");
  const watchIdRef = useRef<number | null>(null);
  // Where the current route was started from, and when, so GPS updates cannot
  // trigger an endless stream of reroutes.
  const lastRerouteRef = useRef<{ position: LivePosition | null; at: number }>({
    position: null,
    at: 0
  });

  useEffect(() => () => {
    if (watchIdRef.current !== null) navigator.geolocation.clearWatch(watchIdRef.current);
  }, []);

  // A shared link carries the journey in the URL, so opening one runs the
  // search immediately instead of showing an empty planner.
  useEffect(() => {
    const journey = initialJourney.current;
    if (journey) void runRouteSearch(undefined, journey, false);
    // Only for the URL the page was opened with.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Back and forward walk between journeys; a bare URL clears the results.
  useEffect(() => {
    function handlePopState() {
      const journey = readJourneyFromUrl();
      if (!journey) {
        setOrigin("Jomo Kenyatta International Airport, Nairobi");
        setDestination("Westlands, Nairobi");
        setRoute(null);
        setWeather(null);
    setAirQuality(null);
    setDaylight(null);
    setRainOutlook(null);
        setRouteWeather(null);
        setRouteSegments(null);
        setSegmentPredictions(null);
        setLiveFlow(null);
        setTrafficHistory(null);
        setIncidents(null);
        setFlowMessage("");
        setError("");
        return;
      }
      setOrigin(journey.origin);
      setDestination(journey.destination);
      void runRouteSearch(undefined, journey, false);
    }
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function toggleTracking() {
    if (tracking) {
      if (watchIdRef.current !== null) {
        navigator.geolocation.clearWatch(watchIdRef.current);
        watchIdRef.current = null;
      }
      setTracking(false);
      return;
    }
    if (!("geolocation" in navigator)) {
      setGeoError("This browser does not expose a geolocation API.");
      return;
    }
    watchIdRef.current = navigator.geolocation.watchPosition(
      (position) => {
        setCurrentPosition({ latitude: position.coords.latitude, longitude: position.coords.longitude });
        setGeoError("");
      },
      (failure) => setGeoError(failure.message || "Location permission was denied."),
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 20000 }
    );
    setTracking(true);
  }

  useEffect(() => {
    fetch(`${API_BASE}/api/v1/predictions/status?model=${encodeURIComponent(selectedModel)}`)
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        if (data) setPredictionStatus(data as PredictionStatus);
      })
      .catch(() => setPredictionStatus(null));

    // How close the captured Kenyan observations are to being trainable.
    fetch(`${API_BASE}/api/v1/predictions/kenya-readiness`)
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        if (data) setKenyaReadiness(data as KenyaReadiness);
      })
      .catch(() => setKenyaReadiness(null));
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

  // A quiet half-minute tick: the arrival planner and the "reading is N min
  // old" caption need to move without re-fetching anything.
  useEffect(() => {
    if (!route) return;
    const ticker = window.setInterval(() => setNowTick(Date.now()), 30_000);
    return () => window.clearInterval(ticker);
  }, [route]);

  /**
   * Load weather, matched roads, forecasts and live colours for one route
   * option. Reused both for a fresh search and for switching between the
   * provider's alternatives, so choosing a route reloads everything that
   * depends on its geometry.
   */
  async function loadJourneyDetails(data: RouteResponse, index: number) {
    setDetailsBusy(true);
    try {
      await fetchJourneyDetails(data, index);
    } finally {
      setDetailsBusy(false);
    }
  }

  async function fetchJourneyDetails(data: RouteResponse, index: number) {
    const geometry = data.routes[index]?.geometry.coordinates ?? [];
    // The previous choice's data must not linger while the new one loads.
    setWeather(null);
    setAirQuality(null);
    setDaylight(null);
    setRainOutlook(null);
    setRouteWeather(null);
    setRouteSegments(null);
    setSegmentPredictions(null);
    setLiveFlow(null);
    setTrafficHistory(null);
    setIncidents(null);
    setFlowMessage("");
    setLastSegmentIds([]);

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

    // Air quality and daylight at the destination, both from Open-Meteo. Each
    // is caught on its own, so one outage never hides the other.
    const destinationQuery = `latitude=${data.destination.latitude}&longitude=${data.destination.longitude}`;
    try {
      const airResponse = await fetch(`${API_BASE}/api/v1/environment/air-quality?${destinationQuery}`);
      if (airResponse.ok) setAirQuality(await airResponse.json() as AirQualityResponse);
    } catch {
      // The card simply stays hidden.
    }
    try {
      const daylightResponse = await fetch(`${API_BASE}/api/v1/environment/daylight?${destinationQuery}`);
      if (daylightResponse.ok) setDaylight(await daylightResponse.json() as DaylightResponse);
    } catch {
      // Without sunset times the warnings card simply omits the daylight line.
    }
    try {
      const rainResponse = await fetch(`${API_BASE}/api/v1/environment/rain-outlook?${destinationQuery}&hours=12`);
      if (rainResponse.ok) setRainOutlook(await rainResponse.json() as RainOutlookResponse);
    } catch {
      // The rain strip stays hidden if the forecast is unreachable.
    }
    if (geometry.length === 0) return;

    // TomTom incidents within 400 m of the line. This is reported incidents
    // only: a road with nothing listed may still be slow, so the card says so.
    try {
      const incidentResponse = await fetch(`${API_BASE}/api/v1/traffic/incidents`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ coordinates: geometry, radius_m: 400 })
      });
      if (incidentResponse.ok) {
        setIncidents(await incidentResponse.json() as IncidentsResponse);
      }
    } catch {
      // The card stays hidden when the incident feed is unreachable.
    }

    const segmentsResponse = await fetch(`${API_BASE}/api/v1/routes/segments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ coordinates: geometry })
    });
    if (!segmentsResponse.ok) return;

    const segmentsData = await segmentsResponse.json() as RouteSegmentsResponse;
    setRouteSegments(segmentsData);
    const segmentIds = segmentsData.segments.map((segment) => segment.road_segment_id);
    setLastSegmentIds(segmentIds);
    if (segmentIds.length === 0) return;

    const predictionsResponse = await fetch(`${API_BASE}/api/v1/predictions/for-segments?model=${encodeURIComponent(selectedModel)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ segment_ids: segmentIds })
    });
    if (predictionsResponse.ok) {
      setSegmentPredictions(await predictionsResponse.json() as SegmentPredictionsResponse);
    }
    // Live congestion colours. A missing provider key answers 503, and the
    // message is shown instead of colouring roads from a guess.
    try {
      const flowResponse = await fetch(`${API_BASE}/api/v1/traffic/flow?segment_ids=${segmentIds.join(",")}`);
      const flowData = await flowResponse.json() as LiveFlowResponse & { detail?: string };
      if (flowResponse.ok) {
        setLiveFlow(flowData);
        setFlowMessage("");
      } else {
        setFlowMessage(flowData.detail || "Live traffic colours are unavailable.");
      }
    } catch {
      setFlowMessage("The live traffic service could not be reached.");
    }
    // Stored readings for these roads. The endpoint accepts at most 15 IDs, so
    // the card reports the first 15 matched roads; an empty list is a fact
    // about the collection job, not about traffic.
    try {
      const historyResponse = await fetch(
        `${API_BASE}/api/v1/traffic/history?segment_ids=${segmentIds.slice(0, 15).join(",")}&hours=24`
      );
      if (historyResponse.ok) {
        setTrafficHistory(await historyResponse.json() as TrafficHistoryResponse);
      }
    } catch {
      // The card simply stays hidden if history is unavailable.
    }
  }

  async function runRouteSearch(
    originCoordinates?: LivePosition,
    values?: JourneyValues,
    updateHistory = true
  ) {
    // An explicit pair comes from the URL (a shared link or the back button),
    // otherwise the search uses what is typed in the form.
    const journeyOrigin = values?.origin ?? origin;
    const journeyDestination = values?.destination ?? destination;
    // Blank stop rows are ignored, so a half-filled row never becomes a request.
    const journeyStops = (values?.stops ?? stops).map((stop) => stop.trim()).filter(Boolean);
    setBusy(true);
    setError("");
    setRoute(null);
    setWeather(null);
    setAirQuality(null);
    setDaylight(null);
    setRainOutlook(null);
    setRouteWeather(null);
    setRouteSegments(null);
    setSegmentPredictions(null);
    setLiveFlow(null);
    setTrafficHistory(null);
    setIncidents(null);
    setFlowMessage("");
    // Where this route started, so a live-position update cannot immediately
    // request the same route again.
    lastRerouteRef.current = {
      position: originCoordinates ?? (tracking ? currentPosition : null),
      at: Date.now()
    };
    try {
      const response = await fetch(`${API_BASE}/api/v1/routes/preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          origin: journeyOrigin,
          destination: journeyDestination,
          ...(journeyStops.length > 0 ? { waypoints: journeyStops } : {}),
          ...(originCoordinates ? { origin_coordinates: originCoordinates } : {})
        })
      });
      const data = await response.json() as RouteResponse & { detail?: string };
      if (!response.ok) throw new Error(data.detail || "Route search failed.");
      setRoute(data);
      // Only a successful journey becomes a history entry, so the back button
      // walks between real searches instead of failed ones.
      if (updateHistory) {
        const current = readJourneyFromUrl();
        const sameStops = (current?.stops ?? []).join("|") === journeyStops.join("|");
        if (!current || current.origin !== journeyOrigin || current.destination !== journeyDestination || !sameStops) {
          const url = new URL(window.location.href);
          url.searchParams.set("from", journeyOrigin);
          url.searchParams.set("to", journeyDestination);
          url.searchParams.delete("via");
          for (const stop of journeyStops) url.searchParams.append("via", stop);
          window.history.pushState({ from: journeyOrigin, to: journeyDestination }, "", url);
        }
        setRecentJourneys(
          saveRecentJourney({ origin: journeyOrigin, destination: journeyDestination, stops: journeyStops })
        );
      }
      setSelectedRouteIndex(0);
      await loadJourneyDetails(data, 0);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "An unexpected error occurred.");
    } finally {
      setBusy(false);
    }
  }

  function addStop() {
    setStops((current) => (current.length >= MAX_STOPS ? current : [...current, ""]));
  }

  function updateStop(index: number, value: string) {
    setStops((current) => current.map((stop, position) => (position === index ? value : stop)));
  }

  function removeStop(index: number) {
    setStops((current) => current.filter((_, position) => position !== index));
  }

  async function selectRoute(index: number) {
    if (!route || index === selectedRouteIndex) return;
    setSelectedRouteIndex(index);
    await loadJourneyDetails(route, index);
  }

  /** The current URL already carries this journey, so copying it shares it. */
  async function copyJourneyLink() {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setLinkCopied(true);
      window.setTimeout(() => setLinkCopied(false), 2500);
    } catch {
      setLinkCopied(false);
    }
  }

  /**
   * Hand the journey to the phone's share sheet when one exists (WhatsApp,
   * SMS, email...), otherwise fall back to copying the link.
   */
  async function shareJourney() {
    if ("share" in navigator) {
      try {
        await navigator.share({
          title: "TrafficMind journey",
          text: `${origin} → ${destination}`,
          url: window.location.href
        });
        return;
      } catch {
        // A cancelled share sheet is not an error; the link is still in the bar.
        return;
      }
    }
    await copyJourneyLink();
  }

  /**
   * A plain-text snapshot for WhatsApp or SMS: route, estimate, live bands,
   * air quality, fuel and the link, with the same honesty as the screen. The
   * copy button and the WhatsApp link both use this one text, so they cannot
   * drift apart.
   */
  function journeySummaryText(): string {
    if (!route || !selectedRoute) return "";
    const minutes = Math.round(selectedRoute.duration_s / 60);
    const trafficLine =
      flowSegments.length > 0
        ? `Live traffic: ${bandCounts.heavy} heavy, ${bandCounts.moderate} busy, ${bandCounts.light + bandCounts.free_flow} flowing of ${flowSegments.length} measured roads (TomTom, ${eatClock(liveFlow?.observed_at)} EAT)`
        : "Live traffic: not available for this journey";
    const incidentLine =
      incidents && incidents.mode === "route" && incidents.incidents.length > 0
        ? `Reported on this route: ${incidents.incidents
            .slice(0, 3)
            .map((incident) => `${incident.category} near ${incident.from ?? "the route"}`)
            .join("; ")} (TomTom)`
        : "";
    const lines = [
      `TrafficMind Kenya — ${route.origin.name} → ${route.destination.name}`,
      `Route: ${(selectedRoute.distance_m / 1000).toFixed(1)} km, about ${minutes} min (router estimate)`,
      `Arrive about ${arrivalTimeLabel(selectedRoute.duration_s)} EAT if you leave now`,
      trafficLine,
      incidentLine,
      airQuality
        ? `Air quality at destination: US AQI ${airQuality.us_aqi ?? "--"} (${airQuality.band}), modelled by CAMS`
        : "",
      `Fuel: about ${fuelLitres.toFixed(2)} L · KES ${Math.round(fuelLitres * fuelPricePerLitre)} (${fuelType}, ${fuelTown}, EPRA cap ${fuelPricePerLitre.toFixed(2)}/L)`,
      `Link: ${window.location.href}`,
      "Bands are live readings; places come from OpenStreetMap. Duration is a router estimate and can change."
    ].filter(Boolean);
    return lines.join("\n");
  }

  async function copyJourneySummary() {
    const summary = journeySummaryText();
    if (!summary) return;
    try {
      await navigator.clipboard.writeText(summary);
      setSummaryCopied(true);
      window.setTimeout(() => setSummaryCopied(false), 2500);
    } catch {
      setError("The browser blocked clipboard access, so the summary was not copied.");
    }
  }

  /** Re-run a saved journey straight from its chip. */
  async function runRecentJourney(journey: JourneyValues) {
    setOrigin(journey.origin);
    setDestination(journey.destination);
    setStops(journey.stops ?? []);
    await runRouteSearch(undefined, journey);
    if (window.matchMedia("(max-width: 700px)").matches) {
      resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function clearRecentJourneys() {
    window.localStorage.removeItem(RECENT_JOURNEYS_KEY);
    setRecentJourneys([]);
  }

  function savePlace(slot: "home" | "work") {
    const journey: JourneyValues = {
      origin: origin.trim(),
      destination: destination.trim(),
      stops: stops.map((stop) => stop.trim()).filter(Boolean)
    };
    if (!journey.origin || !journey.destination) {
      setError("Enter a start and a destination before saving a shortcut.");
      return;
    }
    setSavedPlaces(writeSavedPlaces({ ...savedPlaces, [slot]: journey }));
  }

  function removePlace(slot: "home" | "work") {
    const next = { ...savedPlaces };
    delete next[slot];
    setSavedPlaces(writeSavedPlaces(next));
  }

  function changeMapStyle(style: "liberty" | "bright" | "positron") {
    setMapStyle(style);
    try {
      window.localStorage.setItem("trafficmind.mapStyle", style);
    } catch {
      // The toggle still works this session without persisted preference.
    }
  }

  /**
   * Ask the live provider for the same roads again. One call on demand, so the
   * colours and the time-loss estimate can be brought up to date without
   * re-planning the journey — and without spending quota unattended.
   */
  async function refreshLiveTraffic() {
    if (lastSegmentIds.length === 0) return;
    setFlowRefreshing(true);
    try {
      const response = await fetch(`${API_BASE}/api/v1/traffic/flow?segment_ids=${lastSegmentIds.join(",")}`);
      const data = await response.json() as LiveFlowResponse & { detail?: string };
      if (response.ok) {
        setLiveFlow(data);
        setFlowMessage("");
        setNowTick(Date.now());
      } else {
        setFlowMessage(data.detail || "Live traffic colours are unavailable.");
      }
    } catch {
      setFlowMessage("The live traffic service could not be reached.");
    } finally {
      setFlowRefreshing(false);
    }
  }

  /**
   * Hand the driving directions to a driver in plain text — the shape that
   * survives a WhatsApp paste, unlike a link they have to open.
   */
  async function copyDirections() {
    if (!selectedRoute?.steps || selectedRoute.steps.length === 0) return;
    const steps = selectedRoute.steps
      .map((step, index) => `${index + 1}. ${stepInstruction(step)} (${stepDistance(step.distance_m)})`)
      .join("\n");
    const text = `${origin} → ${destination}\n${steps}\n\nAbout ${Math.round(selectedRoute.duration_s / 60)} min, ${(selectedRoute.distance_m / 1000).toFixed(1)} km. Planned with TrafficMind Kenya; durations are router estimates.`;
    try {
      await navigator.clipboard.writeText(text);
      setDirectionsCopied(true);
      window.setTimeout(() => setDirectionsCopied(false), 2500);
    } catch {
      setDirectionsCopied(false);
    }
  }

  /** Swap the two ends of the journey; stops travel with them in reverse. */
  function swapEndpoints() {
    setOrigin(destination);
    setDestination(origin);
    setStops((current) => [...current].reverse());
  }

  async function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await runRouteSearch();
    // On a phone the results sit below the map, so bring them into view once
    // the journey has actually loaded. GPS re-routes deliberately skip this.
    if (window.matchMedia("(max-width: 700px)").matches) {
      resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  // Drive the route from the live position: when the vehicle has moved far
  // enough and enough time has passed, request the route again starting where
  // it actually is, so matched segments and predictions follow the car.
  useEffect(() => {
    if (!tracking || !currentPosition || !route) return;
    const { position, at } = lastRerouteRef.current;
    const movedKm = position ? distanceKm(position, currentPosition) : Number.POSITIVE_INFINITY;
    if (movedKm < REROUTE_DISTANCE_KM || Date.now() - at < REROUTE_INTERVAL_MS) return;
    void runRouteSearch(currentPosition);
  }, [tracking, currentPosition, route]);

  async function handleAskAssistant(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await askAssistant(assistantQuestion);
  }

  /**
   * Ask the knowledge base directly. Failures are shown rather than swallowed:
   * "nothing happened" is the one outcome a user cannot diagnose.
   */
  async function askAssistant(question: string) {
    if (!question.trim()) {
      setAssistantError("Type a question first.");
      return;
    }
    setAssistantBusy(true);
    setAssistantAnswer(null);
    setAssistantError("");
    try {
      const response = await fetch(`${API_BASE}/api/v1/assistant/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question })
      });
      const data = await response.json() as AssistantResponse & { detail?: string };
      if (!response.ok) {
        setAssistantError(data.detail || `The assistant service answered ${response.status}.`);
        return;
      }
      setAssistantAnswer(data);
    } catch {
      setAssistantError("The assistant service could not be reached.");
    } finally {
      setAssistantBusy(false);
    }
  }

  const selectedRoute = route?.routes[selectedRouteIndex] ?? route?.routes[0];
  // Everything except the chosen route is drawn as a faint guide line.
  const routeAlternatives = (route?.routes ?? [])
    .filter((_, index) => index !== selectedRouteIndex)
    .map((option) => option.geometry.coordinates);
  const fastestDuration = route ? Math.min(...route.routes.map((option) => option.duration_s)) : 0;

  // EPRA sets one cap per town and fuel grade; the card shows which row it used.
  const fuelPricePerLitre = EPRA_FUEL_PRICES[fuelTown]?.[fuelType] ?? EPRA_FUEL_PRICES.Nairobi.petrol;
  const fuelLitres = selectedRoute ? (selectedRoute.distance_m / 1000) * (FUEL_LITRES_PER_100KM / 100) : 0;
  const fuelCostKes = (distanceMetres: number) =>
    Math.round((distanceMetres / 1000) * (FUEL_LITRES_PER_100KM / 100) * fuelPricePerLitre);

  /** WhatsApp receives the same snapshot as the copy button, link included. */
  const whatsappShareHref = route && selectedRoute
    ? `https://wa.me/?text=${encodeURIComponent(journeySummaryText())}`
    : "";

  // Only the hours still ahead, so a forecast fetched a while ago never shows
  // rain that has already passed.
  const rainHours = (rainOutlook?.hours ?? [])
    .filter((hour) => hour.time >= eastAfricaHourStamp())
    .slice(0, 6);

  // The forecast hour matching the estimated arrival, so the line describes
  // the weather when you get there rather than the weather now.
  const arrivalHourEntry = (() => {
    if (!selectedRoute) return null;
    const arrivalMinutes = eatMinutesOfDay(new Date(Date.now() + selectedRoute.duration_s * 1000));
    const hourLabel = String(Math.floor(arrivalMinutes / 60)).padStart(2, "0");
    return rainHours.find((hour) => hour.time.slice(11, 13) === hourLabel) ?? null;
  })();

  // Only roads the provider actually measured get coloured; the rest stay
  // uncoloured rather than being painted with an assumption.
  const segmentColours: SegmentColour[] = (liveFlow?.segments ?? []).flatMap((flow) => {
    const matched = routeSegments?.segments.find((segment) => segment.road_segment_id === flow.road_segment_id);
    if (!matched) return [];
    return matched.geometry.map((coordinates) => ({ coordinates, congestion: flow.congestion }));
  });

  // OSM speed limits for the matched roads, where the data records one.
  const speedLimits = new Map<number, number | null>(
    (segmentPredictions?.segments ?? []).map((segment) => [segment.road_segment_id, segment.speed_limit_kmh])
  );

  const flowSegments = liveFlow?.segments ?? [];
  const bandCounts: Record<CongestionLevel, number> = {
    heavy: flowSegments.filter((segment) => segment.congestion === "heavy").length,
    moderate: flowSegments.filter((segment) => segment.congestion === "moderate").length,
    light: flowSegments.filter((segment) => segment.congestion === "light").length,
    free_flow: flowSegments.filter((segment) => segment.congestion === "free_flow").length
  };
  const worstFlow = flowSegments.reduce<LiveFlowSegment | null>((worst, segment) => {
    if (!worst) return segment;
    const share = segment.current_speed_kmh / segment.free_flow_speed_kmh;
    const worstShare = worst.current_speed_kmh / worst.free_flow_speed_kmh;
    return share < worstShare ? segment : worst;
  }, null);
  const worstBand: CongestionLevel =
    bandCounts.heavy > 0 ? "heavy"
      : bandCounts.moderate > 0 ? "moderate"
        : bandCounts.light > 0 ? "light" : "free_flow";
  const flowHeadline =
    bandCounts.heavy > 0 ? `Heavy traffic on ${bandCounts.heavy} of ${flowSegments.length} roads`
      : bandCounts.moderate > 0 ? `Traffic is building on ${bandCounts.moderate} of ${flowSegments.length} roads`
        : `All ${flowSegments.length} measured roads are flowing`;

  /**
   * Departure advice: compare the roads' live average speed with the model's
   * short-horizon forecast, and surface the horizon with the largest expected
   * change. Only the benchmark demo model feeds this, so the card says so.
   */
  const DEPARTURE_SIGNIFICANT_KMH = 3;
  const departureAdvice = (() => {
    if (flowSegments.length === 0 || !segmentPredictions || segmentPredictions.segments.length === 0) return null;
    const nowAvg = flowSegments.reduce((sum, segment) => sum + segment.current_speed_kmh, 0) / flowSegments.length;
    const horizonTotals = new Map<number, { total: number; count: number }>();
    for (const segment of segmentPredictions.segments) {
      for (const prediction of segment.predictions) {
        const bucket = horizonTotals.get(prediction.horizon_minutes) ?? { total: 0, count: 0 };
        bucket.total += prediction.predicted_speed_kmh;
        bucket.count += 1;
        horizonTotals.set(prediction.horizon_minutes, bucket);
      }
    }
    let best: { horizon: number; avg: number; delta: number } | null = null;
    for (const [horizon, bucket] of horizonTotals) {
      if (bucket.count === 0) continue;
      const delta = bucket.total / bucket.count - nowAvg;
      if (!best || Math.abs(delta) > Math.abs(best.delta)) best = { horizon, avg: bucket.total / bucket.count, delta };
    }
    if (!best) return null;
    const roundedDelta = Math.round(best.delta);
    const direction =
      roundedDelta <= -DEPARTURE_SIGNIFICANT_KMH ? "leave-now"
        : roundedDelta >= DEPARTURE_SIGNIFICANT_KMH ? "wait" : "flat";
    return { ...best, roundedDelta, direction, nowAvg };
  })();
  const flowUpdatedAt = liveFlow
    ? new Intl.DateTimeFormat("en-GB", {
        timeZone: EAST_AFRICA_TIME_ZONE,
        hour: "2-digit",
        minute: "2-digit",
        hour12: false
      }).format(new Date(liveFlow.observed_at))
    : "";

  /** How old the live reading is, so "now" is never implied beyond the data. */
  const trafficAgeMinutes = liveFlow
    ? Math.max(0, Math.round((nowTick - new Date(liveFlow.observed_at).getTime()) / 60_000))
    : null;

  /**
   * Where the journey's time goes: for every road with a live reading, the
   * minutes it costs now minus the minutes it would cost at free flow. Only
   * measured roads are counted, so the total is a floor, not the whole trip.
   */
  const timeLoss = (() => {
    if (!liveFlow || !routeSegments) return null;
    const rows = liveFlow.segments
      .flatMap((flow) => {
        const matched = routeSegments.segments.find((segment) => segment.road_segment_id === flow.road_segment_id);
        if (!matched || flow.road_closure) return [];
        if (!(flow.current_speed_kmh > 0) || !(flow.free_flow_speed_kmh > 0)) return [];
        const delayMin =
          (matched.overlap_km / flow.current_speed_kmh - matched.overlap_km / flow.free_flow_speed_kmh) * 60;
        if (!(delayMin > 0.1)) return [];
        return [{
          id: flow.road_segment_id,
          roadName: flow.road_name,
          delayMin,
          currentKmh: flow.current_speed_kmh,
          freeKmh: flow.free_flow_speed_kmh,
          km: matched.overlap_km
        }];
      })
      .sort((left, right) => right.delayMin - left.delayMin);
    return {
      totalMin: rows.reduce((sum, row) => sum + row.delayMin, 0),
      rows: rows.slice(0, 3),
      measured: liveFlow.segments.length
    };
  })();

  /**
   * Warnings are assembled only from readings already on the page: closures and
   * heavy bands from TomTom, rain chance from Open-Meteo. With no supporting
   * reading, no warning is invented.
   */
  const tripWarnings = (() => {
    const warnings: { key: string; text: string; severe: boolean }[] = [];
    for (const flow of flowSegments) {
      if (flow.road_closure) {
        warnings.push({
          key: `closure-${flow.road_segment_id}`,
          text: `Road closure reported on ${flow.road_name}.`,
          severe: true
        });
      }
    }
    const rainChance = routeWeather?.summary.precipitation_probability_max ?? null;
    if (rainChance !== null && rainChance >= 50) {
      warnings.push({
        key: "rain",
        text: `Rain likely somewhere on this route (${Math.round(rainChance)}% peak chance) — wet roads stretch braking distances.`,
        severe: false
      });
    }
    if (bandCounts.heavy > 0) {
      warnings.push({
        key: "heavy",
        text: `Heavy traffic on ${bandCounts.heavy} of ${flowSegments.length} measured roads — allow extra time.`,
        severe: false
      });
    }
    // Daylight is the destination's computed sunrise/sunset for today, compared
    // with the estimated arrival clock time in EAT.
    if (selectedRoute && daylight) {
      const sunriseMinutes = clockMinutes(daylight.sunrise);
      const sunsetMinutes = clockMinutes(daylight.sunset);
      if (sunriseMinutes !== null && sunsetMinutes !== null) {
        const arrivalMinutes = eatMinutesOfDay(new Date(Date.now() + selectedRoute.duration_s * 1000));
        if (arrivalMinutes >= sunsetMinutes || arrivalMinutes < sunriseMinutes) {
          warnings.push({
            key: "dark",
            text: `You would arrive around ${arrivalTimeLabel(selectedRoute.duration_s)} EAT, outside daylight (sunrise ${daylight.sunrise.slice(11, 16)}, sunset ${daylight.sunset.slice(11, 16)}).`,
            severe: false
          });
        }
      }
    }
    return warnings;
  })();

  /**
   * Arrival planner: the latest departure that still reaches the target clock
   * time, using the router's estimate and Kenyan time. It says plainly that the
   * duration is an estimate and that live traffic can still change it.
   */
  const arrivalPlan = (() => {
    if (!selectedRoute || !arrivalTarget) return null;
    const match = /^(\d{1,2}):(\d{2})$/.exec(arrivalTarget);
    if (!match) return null;
    const target = Number(match[1]) * 60 + Number(match[2]);
    if (target > 1439) return null;
    const nowMinutes = eatMinutesOfDay(new Date(nowTick));
    const durationMinutes = Math.max(1, Math.round(selectedRoute.duration_s / 60));
    const targetAbsolute = target <= nowMinutes ? target + 1440 : target;
    const leaveAbsolute = targetAbsolute - durationMinutes;
    const minutesUntilLeave = leaveAbsolute - nowMinutes;
    return {
      targetClock: clockLabel(target),
      leaveClock: clockLabel(leaveAbsolute),
      minutesUntilLeave,
      minutesLate: -minutesUntilLeave,
      durationMinutes,
      arrivalNowClock: clockLabel(nowMinutes + durationMinutes),
      startAt: nowTick + Math.max(0, minutesUntilLeave) * 60_000
    };
  })();
  // Which police stations, hospitals and embassies sit close to the chosen
  // route. Asked of the seeded places table for the route's own bounding box,
  // so it costs one indexed query per route and never an upstream call.
  useEffect(() => {
    const line = selectedRoute?.geometry.coordinates;
    if (!line || line.length < 2) {
      setRouteEssentials([]);
      setRouteSchools([]);
      setEmergencyPlaces({ police: null, hospital: null });
      return;
    }
    const latitudes = line.map(([, latitude]) => latitude);
    const longitudes = line.map(([longitude]) => longitude);
    const params = new URLSearchParams({
      south: Math.min(...latitudes).toFixed(5),
      west: Math.min(...longitudes).toFixed(5),
      north: Math.max(...latitudes).toFixed(5),
      east: Math.max(...longitudes).toFixed(5),
      categories: "police,hospital,embassy,school",
      limit: "120"
    });
    let cancelled = false;
    void (async () => {
      try {
        const response = await fetch(`${API_BASE}/api/v1/landmarks?${params.toString()}`);
        if (!response.ok) return;
        const data = (await response.json()) as {
          places: { id: number; name: string | null; category: string; latitude: number; longitude: number }[];
        };
        if (cancelled) return;
        const nearby = (data.places ?? [])
          .map((place) => ({ id: place.id, name: place.name, category: place.category, km: distanceToRouteKm(place.latitude, place.longitude, line) }))
          .sort((left, right) => left.km - right.km);
        setRouteEssentials(nearby.filter((place) => place.category !== "school" && place.km <= 0.8).slice(0, 4));
        setRouteSchools(nearby.filter((place) => place.category === "school" && place.km <= 1).slice(0, 3));
        // The emergency rows use the whole returned box, not the 800 m band:
        // in an emergency a hospital 2 km away is still the nearest one.
        setEmergencyPlaces({
          police: nearby.find((place) => place.category === "police") ?? null,
          hospital: nearby.find((place) => place.category === "hospital") ?? null
        });
      } catch {
        // The card simply stays hidden if the places API is unreachable.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedRoute]);

  // Nearest mapped police station and hospital to the live position. The key
  // is rounded to about a kilometre so a moving pin does not refetch on every
  // GPS update, while still following the vehicle across the city.
  const positionKey = currentPosition
    ? `${currentPosition.latitude.toFixed(2)}:${currentPosition.longitude.toFixed(2)}`
    : "";
  useEffect(() => {
    if (!currentPosition) {
      setNearbyNow({ police: null, hospital: null });
      return;
    }
    const { latitude, longitude } = currentPosition;
    const params = new URLSearchParams({
      south: (latitude - 0.04).toFixed(5),
      west: (longitude - 0.04).toFixed(5),
      north: (latitude + 0.04).toFixed(5),
      east: (longitude + 0.04).toFixed(5),
      categories: "police,hospital",
      limit: "20"
    });
    let cancelled = false;
    void (async () => {
      try {
        const response = await fetch(`${API_BASE}/api/v1/landmarks?${params.toString()}`);
        if (!response.ok) return;
        const data = (await response.json()) as {
          places: { id: number; name: string | null; category: string; latitude: number; longitude: number }[];
        };
        if (cancelled) return;
        const ranked = (data.places ?? [])
          .map((place) => ({
            name: place.name,
            category: place.category,
            km: distanceKm(currentPosition, { latitude: place.latitude, longitude: place.longitude })
          }))
          .sort((left, right) => left.km - right.km);
        setNearbyNow({
          police: ranked.find((place) => place.category === "police") ?? null,
          hospital: ranked.find((place) => place.category === "hospital") ?? null
        });
      } catch {
        // The card stays hidden when the places API cannot be reached.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [positionKey]);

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
            <button type="button" className="swap-endpoints" onClick={swapEndpoints}>
              Swap start and destination
            </button>
            {stops.map((stop, index) => (
              <div className="stop-row" key={index}>
                <PlaceAutocomplete
                  label={`Stop ${index + 1}`}
                  value={stop}
                  placeholder="e.g. Kencom, Nairobi"
                  onChange={(value) => updateStop(index, value)}
                  required={false}
                />
                <button
                  type="button"
                  className="stop-remove"
                  onClick={() => removeStop(index)}
                  aria-label={`Remove stop ${index + 1}`}
                >
                  ×
                </button>
              </div>
            ))}
            {stops.length < MAX_STOPS && (
              <button type="button" className="add-stop" onClick={addStop}>
                + Add a stop
              </button>
            )}
            <PlaceAutocomplete
              label="Destination"
              value={destination}
              placeholder="Westlands, Nairobi"
              onChange={setDestination}
            />
            <button type="submit" disabled={busy}>{busy ? "Analyzing journey..." : "Analyze my journey"}</button>
          </form>
          {recentJourneys.length > 0 && (
            <div className="recent-journeys">
              <p className="eyebrow">RECENT JOURNEYS</p>
              <div className="recent-list">
                {recentJourneys.map((journey) => (
                  <button
                    type="button"
                    // The same endpoints can appear twice with different stops,
                    // so the stops are part of what makes a chip unique.
                    key={`${journey.origin}-${journey.destination}-${(journey.stops ?? []).join("|")}`}
                    onClick={() => void runRecentJourney(journey)}
                  >
                    {journey.origin} → {journey.destination}
                    {journey.stops && journey.stops.length > 0 ? ` via ${journey.stops.join(", ")}` : ""}
                  </button>
                ))}
                <button type="button" className="recent-clear" onClick={clearRecentJourneys}>Clear</button>
              </div>
              <small>Kept in this browser only — nothing is uploaded.</small>
            </div>
          )}
          <div className="saved-places">
            <p className="eyebrow">HOME &amp; WORK</p>
            <div className="saved-list">
              {(["home", "work"] as const).map((slot) => {
                const saved = savedPlaces[slot];
                const label = slot === "home" ? "Home" : "Work";
                if (!saved) {
                  return (
                    <button type="button" className="saved-empty" key={slot} onClick={() => savePlace(slot)}>
                      Save this trip as {label}
                    </button>
                  );
                }
                return (
                  <span className="saved-item" key={slot}>
                    <button
                      type="button"
                      className="saved-load"
                      onClick={() => void runRecentJourney(saved)}
                      title={`${saved.origin} → ${saved.destination}`}
                    >
                      {label}
                      <small>{saved.origin} → {saved.destination}</small>
                    </button>
                    <button type="button" className="saved-set" onClick={() => savePlace(slot)}>
                      Set
                    </button>
                    <button
                      type="button"
                      className="saved-remove"
                      onClick={() => removePlace(slot)}
                      aria-label={`Remove ${label} shortcut`}
                    >
                      ×
                    </button>
                  </span>
                );
              })}
            </div>
            <small>Saved in this browser only.</small>
          </div>
          {error && <div className="error-message">{error}</div>}
          <div className="live-position">
            <button type="button" className="secondary" onClick={toggleTracking}>
              {tracking ? "Stop live position" : "Track my live position"}
            </button>
            {route && (
              <button type="button" className="secondary" onClick={() => void shareJourney()}>
                {linkCopied ? "Link copied" : "share" in navigator ? "Share journey" : "Copy journey link"}
              </button>
            )}
            {route && selectedRoute && (
              <button type="button" className="secondary" onClick={() => void copyJourneySummary()}>
                {summaryCopied ? "Summary copied" : "Copy trip summary"}
              </button>
            )}
            {whatsappShareHref && (
              <a
                className="secondary button-link"
                href={whatsappShareHref}
                target="_blank"
                rel="noopener noreferrer"
              >
                Send on WhatsApp
              </a>
            )}
            {currentPosition && (
              <p className="muted">
                Live position {currentPosition.latitude.toFixed(5)}, {currentPosition.longitude.toFixed(5)}
                {tracking ? " · the route is recalculated as you move" : ""}
              </p>
            )}
            {currentPosition && (nearbyNow.police || nearbyNow.hospital) && (
              <div className="nearby-now">
                <p className="eyebrow">NEAR YOU NOW</p>
                {nearbyNow.police && (
                  <span>
                    Police · {nearbyNow.police.name || "mapped station"} ·{" "}
                    {nearbyNow.police.km.toFixed(1)} km
                  </span>
                )}
                {nearbyNow.hospital && (
                  <span>
                    Hospital · {nearbyNow.hospital.name || "mapped hospital"} ·{" "}
                    {nearbyNow.hospital.km.toFixed(1)} km
                  </span>
                )}
                <small>Nearest mapped places to your device, from OpenStreetMap.</small>
              </div>
            )}
            {geoError && <p className="error-message">{geoError}</p>}
          </div>
          <div className="data-status">
            <p className="eyebrow">DATA CONNECTIONS</p>
            <div className="status-row"><span>Map tiles</span><strong className="connected">OpenStreetMap</strong></div>
            <div className="status-row"><span>Address search</span><strong className="connected">Photon (OSM)</strong></div>
            <div className="status-row"><span>Routing</span><strong className="connected">{route?.provider === "google" ? "Google Routes" : "OSRM (open)"}</strong></div>
            <div className="status-row"><span>Weather API</span><strong className="connected">Available</strong></div>
            <div className="status-row"><span>Live traffic colours</span><strong className={liveFlow ? "connected" : "pending"}>{liveFlow ? "TomTom" : "Not configured"}</strong></div>
            <div className="status-row"><span>ML prediction</span><strong className={predictionStatus?.model_loaded ? "connected" : "pending"}>{predictionStatus?.model_loaded ? `${predictionStatus.model_name} (benchmark demo)` : "Not trained"}</strong></div>
            <div className="status-row"><span>Computer vision</span><strong className="connected">COCO-SSD (on-device demo)</strong></div>
          </div>
          <div className="assistant-panel">
            <p className="eyebrow">KNOWLEDGE ASSISTANT</p>
            <p className="muted">Ask about Kenyan traffic rules and road safety. Answers are grounded in the local knowledge base.</p>
            <div className="assistant-examples">
              {ASSISTANT_EXAMPLES.map((example) => (
                <button
                  type="button"
                  key={example}
                  onClick={() => {
                    setAssistantQuestion(example);
                    void askAssistant(example);
                  }}
                >
                  {example}
                </button>
              ))}
            </div>
            <form onSubmit={handleAskAssistant}>
              <input value={assistantQuestion} onChange={(event) => setAssistantQuestion(event.target.value)} placeholder="e.g. What is the speed limit on the Expressway?" />
              <button type="submit" disabled={assistantBusy}>{assistantBusy ? "Searching..." : "Ask"}</button>
            </form>
            {assistantBusy && <SkeletonRows rows={2} />}
            {assistantError && <p className="error-message">{assistantError}</p>}
            {assistantAnswer && assistantAnswer.retrieval_count === 0 && (
              <p className="empty-state">
                Nothing in the knowledge base matched that question. Try one of the examples above — they map
                to documents that are actually stored.
              </p>
            )}
            {assistantAnswer && assistantAnswer.retrieval_count > 0 && (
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
          <VisionPanel />
        </section>
        <section className="panel map-panel">
          <div className="map-heading">
            <div><p className="eyebrow">KENYA ROAD NETWORK</p><h2>OpenStreetMap route view</h2></div>
            <div className="map-style-switch" role="group" aria-label="Basemap style">
              {(["liberty", "bright", "positron"] as const).map((style) => (
                <button
                  type="button"
                  key={style}
                  aria-pressed={mapStyle === style}
                  className={mapStyle === style ? "active" : ""}
                  onClick={() => changeMapStyle(style)}
                >
                  {style === "liberty" ? "Standard" : style === "bright" ? "Bright" : "Minimal"}
                </button>
              ))}
            </div>
            <span className="map-tag">NAIROBI PILOT</span>
          </div>
          <Suspense fallback={<div className="map-frame" aria-hidden="true" />}>
            <OsmRouteMap
              key={mapStyle}
              origin={route?.origin ?? null}
              destination={route?.destination ?? null}
              routeCoordinates={selectedRoute?.geometry.coordinates ?? null}
              alternativeRoutes={routeAlternatives}
              currentPosition={currentPosition}
              segmentColours={segmentColours}
              apiBaseUrl={API_BASE}
              trafficOverlay={Boolean(liveFlow)}
              styleUrl={`https://tiles.openfreemap.org/styles/${mapStyle}`}
              onUseDestination={(name) => {
                // The map clicked a mapped place; route to its name from the
                // current start, and let geocoding fail loudly if it cannot.
                setDestination(name);
                if (!origin.trim()) {
                  setError("Destination set from the map. Add a start point to analyze the journey.");
                  return;
                }
                void runRouteSearch(undefined, {
                  origin: origin.trim(),
                  destination: name,
                  stops: stops.map((stop) => stop.trim()).filter(Boolean)
                });
              }}
            />
          </Suspense>
          <p className="map-disclaimer">Map: OpenStreetMap data rendered by OpenFreeMap; the traffic shading is TomTom's live layer, served through this app so the key stays on the server. Without a TomTom key the route stays uncoloured instead of showing guessed congestion.</p>
        </section>
        <section className="panel results-panel" ref={resultsRef} data-tab={resultsTab}>
          <p className="eyebrow">JOURNEY INTELLIGENCE</p>
          <h2>Journey analysis</h2>
          {(busy || detailsBusy) && (
            <p className="panel-status" role="status" aria-live="polite">
              <span className="spinner" aria-hidden="true" />
              {busy ? "Calculating your journey…" : "Loading this route…"}
            </p>
          )}
          {selectedRoute && (
            <div className="results-tabs" role="tablist" aria-label="Journey analysis sections">
              {(["overview", "roads", "forecast"] as const).map((tab) => (
                <button
                  type="button"
                  role="tab"
                  key={tab}
                  aria-selected={resultsTab === tab}
                  className={resultsTab === tab ? "active" : ""}
                  onClick={() => setResultsTab(tab)}
                >
                  {tab}
                </button>
              ))}
            </div>
          )}
          <div className="results-group group-overview">
          {route && route.routes.length === 1 && (
            <p className="route-options-note">
              The routing provider returned a single route for this trip, so there is no alternative to choose from.
            </p>
          )}
          {route && route.routes.length > 1 && (
            <div className="route-options" role="group" aria-label="Route options">
              {route.routes.slice(0, 4).map((option, index) => {
                const extraMinutes = Math.round((option.duration_s - fastestDuration) / 60);
                const active = index === selectedRouteIndex;
                return (
                  <button
                    type="button"
                    key={`route-option-${index}`}
                    className={`route-option${active ? " active" : ""}`}
                    aria-pressed={active}
                    onClick={() => void selectRoute(index)}
                  >
                    <span className="route-option-title">Option {index + 1}</span>
                    <strong>{Math.round(option.duration_s / 60)} min</strong>
                    <small>
                      {(option.distance_m / 1000).toFixed(1)} km
                      {extraMinutes > 0 ? ` · +${extraMinutes} min` : " · fastest"}
                      {" · "}KES {fuelCostKes(option.distance_m).toLocaleString("en-KE")}
                    </small>
                  </button>
                );
              })}
            </div>
          )}
          {selectedRoute ? (
            <div className="result-highlight">
              <span>Estimated route duration</span>
              <strong>{Math.round(selectedRoute.duration_s / 60)} min</strong>
              <small className="arrival-time">Expected arrival {arrivalTimeLabel(selectedRoute.duration_s)} EAT (leaving now)</small>
              <small>{selectedRoute.name ? `${selectedRoute.name} · ` : ""}{(selectedRoute.distance_m / 1000).toFixed(1)} km distance</small>
            </div>
          ) : busy ? (
            <div className="result-highlight" aria-hidden="true">
              <span className="skeleton skeleton-line" />
              <strong className="skeleton skeleton-value-lg" />
              <small className="skeleton skeleton-line" />
            </div>
          ) : <div className="empty-results">
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <circle cx="6" cy="18" r="2.2" />
              <circle cx="18" cy="6" r="2.2" />
              <path d="M8.1 17c3.3 0 2.6-5 5.6-5 2 0 2.2 2 4.2 2" />
            </svg>
            <strong>No journey yet</strong>
            <p>Choose a starting point and a destination, then press Analyze my journey. The route, live congestion colours, weather along the way and road forecasts will appear here.</p>
            <small>Every search gets its own link, so you can share a journey or come back to it later.</small>
          </div>}
          {selectedRoute && (
            <div className="arrival-planner">
              <p className="eyebrow">ARRIVAL PLANNER</p>
              <label className="arrival-field">
                <span>I need to arrive by</span>
                <input
                  type="time"
                  value={arrivalTarget}
                  onChange={(event) => setArrivalTarget(event.target.value)}
                />
              </label>
              {arrivalPlan ? (
                <>
                  <strong>
                    {arrivalPlan.minutesUntilLeave >= 0
                      ? `Leave by ${arrivalPlan.leaveClock} EAT (${arrivalPlan.minutesUntilLeave === 0 ? "now" : `in ${arrivalPlan.minutesUntilLeave} min`}) to arrive by ${arrivalPlan.targetClock}`
                      : `To arrive by ${arrivalPlan.targetClock} you needed to leave ${arrivalPlan.minutesLate} min ago — leaving now reaches about ${arrivalPlan.arrivalNowClock}`}
                  </strong>
                  <small>
                    From this route's estimated {arrivalPlan.durationMinutes} min and Kenya time (EAT). Live
                    traffic can still change it.
                  </small>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() =>
                      saverFile(
                        "trafficmind-arrival.ics",
                        journeyCalendar(
                          destination,
                          selectedRoute.duration_s,
                          `${origin} to ${destination}. Arrive by ${arrivalPlan.targetClock} EAT. Duration is a router estimate, not a measurement.`,
                          new Date(arrivalPlan.startAt)
                        ),
                        "text/calendar;charset=utf-8"
                      )
                    }
                  >
                    Add arrival deadline to calendar
                  </button>
                </>
              ) : (
                <small>Set a time to see the latest departure that still gets you there. Times are Kenyan (EAT).</small>
              )}
            </div>
          )}
          {tripWarnings.length > 0 && (
            <div className={`trip-warnings${tripWarnings.some((warning) => warning.severe) ? " alert-closure" : ""}`}>
              <p className="eyebrow">TRIP WARNINGS</p>
              {tripWarnings.map((warning) => (
                <p className="warning-line" key={warning.key}>{warning.text}</p>
              ))}
              <small>
                Only from readings on this page: TomTom live flow and the Open-Meteo forecast along the
                route. No reading, no warning.
              </small>
            </div>
          )}
          {incidents && incidents.mode === "route" && (
            <div className="incident-card">
              <p className="eyebrow">REPORTED ON THIS ROUTE <span className="demo-tag">TOMTOM</span></p>
              {incidents.incidents.length > 0 ? (
                <>
                  <strong>
                    {incidents.incidents.length} report{incidents.incidents.length === 1 ? "" : "s"} within{" "}
                    {incidents.radius_m} m of this route
                  </strong>
                  <ul className="incident-list">
                    {incidents.incidents.map((incident, index) => (
                      <li
                        key={`incident-${index}-${incident.category}-${incident.latitude}`}
                        className={`incident-row group-${incident.group}`}
                      >
                        <span className="incident-badge">{INCIDENT_GROUP_LABELS[incident.group] ?? incident.category}</span>
                        <span className="incident-where">
                          {incident.from && incident.to ? `${incident.from} → ${incident.to}` : incident.description}
                        </span>
                        <span className="incident-detail">
                          {[
                            incident.delay_minutes > 0 ? `${incident.delay_minutes} min delay` : null,
                            typeof incident.distance_m === "number" ? `${incident.distance_m} m off route` : null,
                            incident.from && incident.to ? incident.description : null
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </span>
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <strong>No incident is listed within {incidents.radius_m} m of this route right now.</strong>
              )}
              <small>
                TomTom lists {incidents.total_in_area} incidents in this journey's area and
                {" "}{incidents.matched ?? 0} near the line, read at {eatClock(incidents.observed_at)} EAT.
                Only reported incidents appear here — a road with none listed can still be slow,
                and the live colours above remain the source for how fast traffic actually moves.
              </small>
            </div>
          )}
          {selectedRoute?.steps && selectedRoute.steps.length > 0 && (
            <div className="directions">
              <div className="directions-header">
                <p className="eyebrow">TURN-BY-TURN DIRECTIONS</p>
                <button type="button" className="copy-directions" onClick={() => void copyDirections()}>
                  {directionsCopied ? "Copied" : "Copy as text"}
                </button>
              </div>
              <ol className="direction-list">
                {selectedRoute.steps.map((step, index) => (
                  <li key={`step-${index}-${step.maneuver}-${step.name}`}>
                    <span>{stepInstruction(step)}</span>
                    <small>{stepDistance(step.distance_m)}</small>
                  </li>
                ))}
              </ol>
              {route?.provider === "osrm" && (
                <small>Steps come from OSRM on OpenStreetMap data. Traffic-aware Google routes do not include them.</small>
              )}
            </div>
          )}
          {flowSegments.length > 0 && (
            <div className={`traffic-summary band-${worstBand}`}>
              <p className="eyebrow">LIVE TRAFFIC ON THIS ROUTE</p>
              <strong>{flowHeadline}</strong>
              {worstFlow && (
                <small>
                  Worst now: {worstFlow.road_name} at {Math.round(worstFlow.current_speed_kmh)} km/h
                  (free flow {Math.round(worstFlow.free_flow_speed_kmh)} km/h)
                </small>
              )}
              <small className="traffic-updated">
                Read at {flowUpdatedAt} EAT from {liveFlow?.provider ?? "the live provider"}
                {trafficAgeMinutes === null ? "" : trafficAgeMinutes >= 1 ? ` · ${trafficAgeMinutes} min ago` : " · just now"}
                {routeSegments && routeSegments.segments.length > flowSegments.length
                  ? ` · measured on ${flowSegments.length} of ${routeSegments.segments.length} matched roads`
                  : ""}
              </small>
              <button
                type="button"
                className="traffic-refresh"
                onClick={() => void refreshLiveTraffic()}
                disabled={flowRefreshing || lastSegmentIds.length === 0}
              >
                {flowRefreshing ? "Refreshing…" : "Refresh reading"}
              </button>
            </div>
          )}
          {timeLoss && timeLoss.measured > 0 && (
            <div className="time-loss">
              <p className="eyebrow">WHERE THE TIME GOES</p>
              <strong>
                {timeLoss.rows.length === 0
                  ? "The measured roads are running at free-flow speed"
                  : `${Math.max(1, Math.round(timeLoss.totalMin))} min lost to traffic on the measured roads`}
              </strong>
              {timeLoss.rows.length > 0 && (
                <div className="delay-list">
                  {timeLoss.rows.map((row) => (
                    <div className="delay-row" key={`delay-${row.id}`}>
                      <span>{row.roadName}</span>
                      <strong>+{Math.max(1, Math.round(row.delayMin))} min</strong>
                      <small>
                        {Math.round(row.currentKmh)} km/h now vs {Math.round(row.freeKmh)} km/h free flow ·{" "}
                        {row.km.toFixed(1)} km of this route
                      </small>
                    </div>
                  ))}
                </div>
              )}
              <small>
                Time on the {timeLoss.measured} roads with a live reading now, minus the same roads at free
                flow. Roads without a reading are excluded, so this is a floor, not the whole trip.
              </small>
            </div>
          )}
          {(selectedRoute || flowSegments.length > 0) && (
            <div className="journey-cost" hidden={!selectedRoute}>
              {selectedRoute && (
                <>
                  <p className="eyebrow">FUEL COST ESTIMATE</p>
                  <div className="fuel-controls">
                    <label>
                      <span>Fuel</span>
                      <select value={fuelType} onChange={(event) => setFuelType(event.target.value as FuelType)}>
                        <option value="petrol">Petrol</option>
                        <option value="diesel">Diesel</option>
                      </select>
                    </label>
                    <label>
                      <span>EPRA price for</span>
                      <select value={fuelTown} onChange={(event) => setFuelTown(event.target.value)}>
                        {Object.keys(EPRA_FUEL_PRICES).map((town) => (
                          <option key={town} value={town}>{town}</option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <strong>KES {Math.round(fuelLitres * fuelPricePerLitre).toLocaleString("en-KE")}</strong>
                  <small>
                    {fuelLitres.toFixed(1)} L at KSh {fuelPricePerLitre.toFixed(2)}/L for{" "}
                    {(selectedRoute.distance_m / 1000).toFixed(1)} km, assuming {FUEL_LITRES_PER_100KM} L/100 km
                    · about {(fuelLitres * CO2_KG_PER_LITRE[fuelType]).toFixed(1)} kg CO₂.
                  </small>
                  <small>
                    Price is the EPRA maximum retail cap for {fuelTown}, {EPRA_PRICE_PERIOD}; town caps differ
                    (Mombasa KSh 220.81 petrol, Mandera KSh 244.62). Consumption is a planning assumption,
                    not your vehicle's measured use.
                  </small>
                </>
              )}
            </div>
          )}
          {routeEssentials.length > 0 && (
            <div className="route-essentials">
              <p className="eyebrow">ALONG YOUR ROUTE</p>
              <div className="essentials-list">
                {routeEssentials.map((place) => (
                  <div className="essential-row" key={place.id}>
                    <strong>{place.name || ESSENTIAL_LABEL[place.category] || "Mapped place"}</strong>
                    <small>
                      {ESSENTIAL_LABEL[place.category] ?? "Place"} ·{" "}
                      {place.km < 0.08 ? "on the route" : `${place.km.toFixed(1)} km off the route`}
                    </small>
                  </div>
                ))}
              </div>
              <small className="essentials-note">
                Within 800 m of this route, mapped by OpenStreetMap. A nearby police station or
                hospital is a mapped place, not a live service status.
              </small>
            </div>
          )}
          {routeSchools.length > 0 && (
            <div className="route-essentials route-schools">
              <p className="eyebrow">SCHOOLS ON THIS ROUTE</p>
              <div className="essentials-list">
                {routeSchools.map((place) => (
                  <div className="essential-row" key={`school-${place.id}`}>
                    <strong>{place.name || "Mapped school"}</strong>
                    <small>
                      School ·{" "}
                      {place.km < 0.08 ? "on the route" : `${place.km.toFixed(1)} km off the route`}
                    </small>
                  </div>
                ))}
              </div>
              <small className="essentials-note">
                Mapped schools within 1 km of the line, from OpenStreetMap. Opening hours, term
                dates and whether children are present are not live data.
              </small>
            </div>
          )}
          {(emergencyPlaces.police || emergencyPlaces.hospital) && (
            <div className="emergency-card">
              <p className="eyebrow">IF YOU NEED HELP</p>
              {emergencyPlaces.police && (
                <div className="essential-row">
                  <strong>{emergencyPlaces.police.name || "Mapped police station"}</strong>
                  <small>Nearest police · {emergencyPlaces.police.km.toFixed(1)} km away</small>
                </div>
              )}
              {emergencyPlaces.hospital && (
                <div className="essential-row">
                  <strong>{emergencyPlaces.hospital.name || "Mapped hospital"}</strong>
                  <small>Nearest hospital · {emergencyPlaces.hospital.km.toFixed(1)} km away</small>
                </div>
              )}
              <small className="emergency-note">
                Kenya emergency lines: <a href="tel:999">999</a> or <a href="tel:112">112</a>. The
                places above are the nearest OpenStreetMap records in this journey's area, not a
                dispatch service.
              </small>
            </div>
          )}
          {selectedRoute && (
            <div className="journey-export">
              <p className="eyebrow">TAKE IT WITH YOU</p>
              <div className="export-buttons">
                <button
                  type="button"
                  onClick={() =>
                    saverFile(
                      "trafficmind-journey.ics",
                      journeyCalendar(
                        destination,
                        selectedRoute.duration_s,
                        `${origin} to ${destination}. ${(selectedRoute.distance_m / 1000).toFixed(1)} km, about ${Math.round(selectedRoute.duration_s / 60)} min. Planned with TrafficMind Kenya.`
                      ),
                      "text/calendar;charset=utf-8"
                    )
                  }
                >
                  Add to calendar
                </button>
                <button
                  type="button"
                  onClick={() =>
                    saverFile(
                      "trafficmind-route.gpx",
                      journeyGpx(`${origin} to ${destination}`, selectedRoute.geometry.coordinates),
                      "application/gpx+xml;charset=utf-8"
                    )
                  }
                >
                  Download route (.gpx)
                </button>
              </div>
              <small>
                The calendar entry plans leaving now and the estimated arrival. The GPX holds the
                route line only; the duration is a router estimate, not a live measurement.
              </small>
            </div>
          )}
          {departureAdvice && (
            <div className={`departure-advisor advisor-${departureAdvice.direction}`}>
              <p className="eyebrow">DEPARTURE ADVISOR <span className="demo-tag">BENCHMARK DEMO</span></p>
              <strong>
                {departureAdvice.direction === "leave-now" &&
                  `Leave now — model expects your roads ~${Math.abs(departureAdvice.roundedDelta)} km/h slower within ${departureAdvice.horizon} min`}
                {departureAdvice.direction === "wait" &&
                  `Leaving in ~${departureAdvice.horizon} min may help — expect ~${departureAdvice.roundedDelta} km/h faster`}
                {departureAdvice.direction === "flat" &&
                  `No meaningful change expected within ${departureAdvice.horizon} min`}
              </strong>
              <small>
                Measured now: {Math.round(departureAdvice.nowAvg)} km/h average across your roads; the model
                forecasts {Math.round(departureAdvice.avg)} km/h at +{departureAdvice.horizon} min. Benchmark demo
                model trained outside Kenya — a signal to weigh, not a promise.
              </small>
            </div>
          )}
          {routeWeather ? (
            <div className="metric-grid">
              <div className="metric"><span>Temperature (journey avg)</span><strong>{formatNumber(routeWeather.summary.temperature_c_avg, " °C")}</strong></div>
              <div className="metric"><span>Rain probability (max)</span><strong>{formatNumber(routeWeather.summary.precipitation_probability_max, " %")}</strong></div>
              <div className="metric"><span>Rainfall (max)</span><strong>{formatNumber(routeWeather.summary.precipitation_mm_max, " mm")}</strong></div>
              <div className="metric"><span>Wind speed (max)</span><strong>{formatNumber(routeWeather.summary.wind_speed_kmh_max, " km/h")}</strong></div>
            </div>
          ) : weather ? (
            <div className="metric-grid">
              <div className="metric"><span>Temperature</span><strong>{formatNumber(weather.current?.temperature_2m, " °C")}</strong></div>
              <div className="metric"><span>Rainfall</span><strong>{formatNumber(weather.current?.precipitation, " mm")}</strong></div>
              <div className="metric"><span>Wind speed</span><strong>{formatNumber(weather.current?.wind_speed_10m, " km/h")}</strong></div>
              <div className="metric"><span>Humidity</span><strong>{formatNumber(weather.current?.relative_humidity_2m, " %")}</strong></div>
            </div>
          ) : route && (busy || detailsBusy) ? (
            <SkeletonMetrics />
          ) : route ? (
            <p className="empty-state">Weather could not be loaded for this journey. The route itself is still shown.</p>
          ) : null}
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
          {airQuality && (
            <div className={`air-quality aqi-${airQuality.band}`}>
              <p className="eyebrow">AIR QUALITY AT DESTINATION</p>
              <strong>
                {airQuality.us_aqi ?? "--"} US AQI · {airQuality.band.replace("-", " ")}
              </strong>
              <small>
                PM2.5 {formatNumber(airQuality.pm2_5, " µg/m³")} · PM10{" "}
                {formatNumber(airQuality.pm10, " µg/m³")} · {airQuality.source}
              </small>
              <small>{airQuality.note}</small>
            </div>
          )}
          {rainHours.length > 0 && (
            <div className="rain-outlook">
              <p className="eyebrow">RAIN OUTLOOK AT DESTINATION</p>
              <div className="rain-bars">
                {rainHours.map((hour) => {
                  const probability = hour.probability ?? 0;
                  return (
                    <div className="rain-hour" key={hour.time}>
                      <span>{hour.time.slice(11, 16)}</span>
                      <div className="rain-bar">
                        <span style={{ height: `${Math.max(4, probability)}%` }} />
                      </div>
                      <small>{hour.probability === null ? "--" : `${hour.probability}%`}</small>
                    </div>
                  );
                })}
              </div>
              <small className="rain-note">
                Open-Meteo hourly forecast for the destination, next six hours. Probability is a
                forecast, not a radar reading of the street.
              </small>
              {arrivalHourEntry && selectedRoute && (
                <small className="rain-arrival">
                  At your estimated arrival ({arrivalTimeLabel(selectedRoute.duration_s)} EAT):{" "}
                  {formatNumber(arrivalHourEntry.temperature_c, "°C")} ·{" "}
                  {arrivalHourEntry.probability === null ? "--" : `${arrivalHourEntry.probability}%`} chance of rain
                </small>
              )}
            </div>
          )}
          </div>
          <div className="results-group group-roads">
          {routeSegments && routeSegments.segments.length > 0 ? (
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
          ) : route && (busy || detailsBusy) ? (
            <div className="road-route">
              <p className="eyebrow">ROADS ON THIS ROUTE</p>
              <SkeletonRows />
            </div>
          ) : route && routeSegments ? (
            <p className="empty-state">No OpenStreetMap road segments matched this route, so there are no roads to colour for this trip.</p>
          ) : null}
          {liveFlow && liveFlow.segments.length > 0 ? (
            <div className="road-route">
              <p className="eyebrow">LIVE TRAFFIC NOW <span className="demo-tag">TOMTOM</span></p>
              <div className="sample-list">
                {liveFlow.segments.slice(0, 6).map((flow) => (
                  <div className="sample-row" key={`flow-${flow.road_segment_id}`}>
                    <span>{flow.road_name}</span>
                    <strong>{Math.round(flow.current_speed_kmh)} km/h</strong>
                    <small>
                      {flow.congestion.replace("_", " ")} · free flow {Math.round(flow.free_flow_speed_kmh)} km/h
                      {flow.road_closure ? " · closed" : ""}
                      {speedLimits.get(flow.road_segment_id)
                        ? ` · limit ${Math.round(speedLimits.get(flow.road_segment_id) as number)} km/h`
                        : ""}
                    </small>
                  </div>
                ))}
              </div>
              <p className="map-disclaimer">Live TomTom flow readings for the roads on this route. The congestion band compares the current speed with the road's free-flow speed. Speed limits come from OpenStreetMap where one is mapped, so an absent limit means OSM has none, not that the road has no limit.</p>
            </div>
          ) : route && (busy || detailsBusy) ? (
            <div className="road-route">
              <p className="eyebrow">LIVE TRAFFIC NOW <span className="demo-tag">TOMTOM</span></p>
              <SkeletonRows rows={2} />
            </div>
          ) : flowMessage ? (
            <p className="empty-state">{flowMessage}</p>
          ) : null}
          {trafficHistory && trafficHistory.count > 0 && (
            <div className="road-route">
              <p className="eyebrow">RECORDED READINGS <span className="demo-tag">LAST 24 H</span></p>
              <div className="sample-list">
                {trafficHistory.observations.slice(0, 5).map((row) => (
                  <div className="sample-row" key={`history-${row.road_segment_id}-${row.observed_at}`}>
                    <span>
                      {routeSegments?.segments.find((segment) => segment.road_segment_id === row.road_segment_id)?.road_name ??
                        `Segment ${row.road_segment_id}`}
                    </span>
                    <strong>
                      {row.average_speed_kmh === null ? "--" : `${Math.round(row.average_speed_kmh)} km/h`}
                    </strong>
                    <small>
                      {row.congestion_level ? row.congestion_level.replace("_", " ") : "band unavailable"} ·{" "}
                      {new Intl.DateTimeFormat("en-GB", {
                        timeZone: EAST_AFRICA_TIME_ZONE,
                        hour: "2-digit",
                        minute: "2-digit",
                        hour12: false
                      }).format(new Date(row.observed_at))}{" "}
                      EAT · {row.data_source ?? "provider"}
                      {row.quality_flag ? ` · ${row.quality_flag.replace("_", " ")}` : ""}
                    </small>
                  </div>
                ))}
              </div>
              <p className="map-disclaimer">
                {trafficHistory.count} stored observation{trafficHistory.count === 1 ? "" : "s"} for the first 15
                matched roads in the last {trafficHistory.window_hours} hours, written by the TrafficMind collection
                job. A road with no row was not captured — that is silence, not free flow.
              </p>
            </div>
          )}
          </div>
          <div className="results-group group-forecast">
          {kenyaReadiness && (
            <div className={`kenya-readiness${kenyaReadiness.ready_for_training ? " ready" : ""}`}>
              <p className="eyebrow">KENYA TRAINING DATA</p>
              <strong>
                {kenyaReadiness.observations} readings · {kenyaReadiness.roads} roads ·{" "}
                {kenyaReadiness.days} day{kenyaReadiness.days === 1 ? "" : "s"} ·{" "}
                {kenyaReadiness.hours_of_day} hour{kenyaReadiness.hours_of_day === 1 ? "" : "s"} of day
              </strong>
              <small>
                {kenyaReadiness.ready_for_training
                  ? "Enough captured data to train a Kenya model: run app.jobs.train_kenya_model. The forecasts above stay benchmark-only until then."
                  : `Not trainable yet — needs ${kenyaReadiness.missing.join(", ")}.`}
              </small>
              <small>{kenyaReadiness.source}. {kenyaReadiness.note}</small>
            </div>
          )}
          {segmentPredictions && segmentPredictions.segments.length > 0 ? (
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
          ) : route && (busy || detailsBusy) ? (
            <div className="road-route">
              <p className="eyebrow">PREDICTED SPEEDS <span className="demo-tag">BENCHMARK DEMO</span></p>
              <SkeletonRows rows={2} />
            </div>
          ) : null}
          </div>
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
