import { useEffect, useRef, useState } from "react";
import {
  AttributionControl,
  LngLatBounds,
  Map as MapLibreMap,
  Marker as MapLibreMarker,
  NavigationControl,
  Popup as MapLibrePopup,
  ScaleControl,
  type ExpressionSpecification,
  type GeoJSONSource
} from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

export type MapPoint = { name: string; latitude: number; longitude: number };

/** Congestion bands returned by the live traffic provider. */
export type CongestionLevel = "heavy" | "moderate" | "light" | "free_flow";

/** One drawable piece of road with its observed congestion band. */
export type SegmentColour = { coordinates: [number, number][]; congestion: CongestionLevel };

/** Red where the road is crawling, yellow when busy, green when it flows. */
export const CONGESTION_STYLE: Record<CongestionLevel, { colour: string; label: string }> = {
  heavy: { colour: "#ef4444", label: "Heavy traffic" },
  moderate: { colour: "#f59e0b", label: "Busy" },
  light: { colour: "#a3e635", label: "Light traffic" },
  free_flow: { colour: "#22c55e", label: "Free flow" }
};

/**
 * The chosen route is a solid indigo line inside a darker casing, so it stays
 * readable on a pale basemap and never competes with the red/amber/green
 * traffic bands that are painted on top of it.
 */
const ROUTE_CASING_COLOUR = "#2f27a0";
const ROUTE_INNER_COLOUR = "#5145e6";
const ROUTE_CASING_WIDTH = 12;
const ROUTE_INNER_WIDTH = 7;
/** Unselected alternatives: pale lilac over a white casing. */
const ALT_INNER_COLOUR = "#bfb8f5";

/** Landmark layers the driver can switch on. Keys match the API's categories. */
export type LandmarkCategory =
  | "police"
  | "hospital"
  | "school"
  | "government"
  | "embassy"
  | "airport"
  | "bus_stop"
  | "shopping";

export const LANDMARK_STYLE: Record<LandmarkCategory, { label: string; colour: string }> = {
  police: { label: "Police", colour: "#1d4ed8" },
  hospital: { label: "Hospitals", colour: "#dc2626" },
  school: { label: "Schools", colour: "#7c3aed" },
  government: { label: "Government", colour: "#0f766e" },
  embassy: { label: "Embassies", colour: "#b45309" },
  airport: { label: "Airports", colour: "#0e7490" },
  bus_stop: { label: "Bus stops", colour: "#475569" },
  shopping: { label: "Shopping", colour: "#be185d" }
};

const LANDMARK_CATEGORIES = Object.keys(LANDMARK_STYLE) as LandmarkCategory[];
/** Bus stops are the densest category, so they only appear once the view is close. */
const BUS_STOP_MIN_ZOOM = 13;
const LANDMARK_LIMIT_PER_CATEGORY = 120;
/**
 * Layers switched on at first paint. The map should open with the places the
 * driver asked for already visible, and bus stops stay off until the user wants
 * the densest layer.
 */
const DEFAULT_LANDMARK_CATEGORIES = LANDMARK_CATEGORIES.filter((category) => category !== "bus_stop");

/** Key-free vector basemap (OpenStreetMap data via OpenFreeMap). */
const DEFAULT_BASEMAP_STYLE_URL = "https://tiles.openfreemap.org/styles/liberty";

/**
 * Free terrain elevation tiles (Mapzen/AWS, terrarium encoding) so the 3D view
 * tilts over real ground instead of a flat sheet. Buildings come from the
 * basemap's own building layer, which OpenFreeMap exposes as fill-extrusions.
 */
const TERRAIN_SOURCE_ID = "terrain-dem";
const TERRAIN_TILES = ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"];
const TERRAIN_ATTRIBUTION = "Elevation: Mapzen / AWS Terrain Tiles";

type Props = {
  origin: MapPoint | null;
  destination: MapPoint | null;
  /** GeoJSON LineString coordinates as [longitude, latitude] pairs. */
  routeCoordinates: [number, number][] | null;
  /** Routes the user did not pick, drawn as faint guides. */
  alternativeRoutes: [number, number][][];
  /** Live device position, updated by the browser as the vehicle moves. */
  currentPosition: { latitude: number; longitude: number } | null;
  /** Road pieces coloured by observed live traffic; empty when unavailable. */
  segmentColours: SegmentColour[];
  /** Base URL of the TrafficMind API, used for the proxied traffic tiles. */
  apiBaseUrl: string;
  /** Whether live traffic is available at all, so the network overlay may load. */
  trafficOverlay: boolean;
  /** The basemap style to draw; the parent remounts the map when it changes. */
  styleUrl?: string;
  /** Called when a landmark popup asks to route to that place. */
  onUseDestination?: (name: string) => void;
};

const NAIROBI_CENTER: [number, number] = [36.8219, -1.2921];

type RouteFeatureCollection = {
  type: "FeatureCollection";
  features: {
    type: "Feature";
    properties: { congestion?: string };
    geometry: { type: "LineString"; coordinates: [number, number][] };
  }[];
};

function lineCollection(lines: { coordinates: [number, number][]; congestion?: CongestionLevel }[]): RouteFeatureCollection {
  return {
    type: "FeatureCollection",
    features: lines
      .filter((line) => line.coordinates.length > 1)
      .map((line) => ({
        type: "Feature",
        properties: line.congestion ? { congestion: line.congestion } : {},
        geometry: { type: "LineString", coordinates: line.coordinates }
      }))
  };
}

/** Start marker: white dot with a dark ring. */
const ORIGIN_SVG =
  '<svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="6.5" fill="#ffffff" stroke="#3c4043" stroke-width="3"/></svg>';

/** Destination marker: red teardrop pin. */
const DESTINATION_SVG =
  '<svg width="26" height="34" viewBox="0 0 26 34" aria-hidden="true"><path d="M13 1C6.9 1 2 5.9 2 12c0 8.2 9.8 20.1 10.2 20.6a1 1 0 0 0 1.6 0C14.2 32.1 24 20.2 24 12 24 5.9 19.1 1 13 1Z" fill="#ea4335" stroke="#ffffff" stroke-width="1.5"/><circle cx="13" cy="12" r="4.6" fill="#ffffff"/></svg>';

function markerElement(svg: string, className: string): HTMLDivElement {
  const element = document.createElement("div");
  element.className = `map-pin ${className}`;
  element.innerHTML = svg;
  return element;
}

/** Great-circle distance in kilometres, used to rank the nearest landmarks. */
function distanceKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const radius = 6371.0088;
  const toRadians = (value: number) => (value * Math.PI) / 180;
  const deltaLat = toRadians(lat2 - lat1);
  const deltaLon = toRadians(lon2 - lon1);
  const h =
    Math.sin(deltaLat / 2) ** 2 +
    Math.cos(toRadians(lat1)) * Math.cos(toRadians(lat2)) * Math.sin(deltaLon / 2) ** 2;
  return 2 * radius * Math.asin(Math.sqrt(h));
}

/** Popup body built as DOM, so a place name from OSM is never parsed as HTML. */
function landmarkPopupBody(name: string | null, category: LandmarkCategory): HTMLElement {
  const body = document.createElement("div");
  const heading = document.createElement("strong");
  heading.textContent = name || LANDMARK_STYLE[category]?.label || "Landmark";
  const caption = document.createElement("small");
  caption.textContent = `${LANDMARK_STYLE[category]?.label ?? "Landmark"} · OpenStreetMap`;
  body.append(heading, caption);
  return body;
}

const congestionColour: ExpressionSpecification = [
  "match",
  ["get", "congestion"],
  "heavy",
  CONGESTION_STYLE.heavy.colour,
  "moderate",
  CONGESTION_STYLE.moderate.colour,
  "light",
  CONGESTION_STYLE.light.colour,
  CONGESTION_STYLE.free_flow.colour
];

/**
 * Only observed delays are painted over the ribbon. Free-flowing roads keep the
 * route colour, the way a navigation map draws it — a green wash over the whole
 * line would hide the route and imply data that is not there.
 */
const delayOnlyOpacity: ExpressionSpecification = [
  "match",
  ["get", "congestion"],
  "heavy",
  1,
  "moderate",
  1,
  0
];

/** Interactive vector map styled like a modern navigation app — no API key required. */
export default function OsmRouteMap({ origin, destination, routeCoordinates, alternativeRoutes, currentPosition, segmentColours, apiBaseUrl, trafficOverlay, styleUrl = DEFAULT_BASEMAP_STYLE_URL, onUseDestination }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const originMarkerRef = useRef<MapLibreMarker | null>(null);
  const destinationMarkerRef = useRef<MapLibreMarker | null>(null);
  const positionMarkerRef = useRef<MapLibreMarker | null>(null);
  // The latest route geometry, so the "Show route" button can re-centre the
  // view even after the user has panned or zoomed somewhere else.
  const routeRef = useRef<[number, number][] | null>(null);
  // "3d" tilts the camera over real terrain; "2d" is the flat plan view. The
  // choice survives a basemap switch, which remounts this component.
  const [viewMode, setViewMode] = useState<"2d" | "3d">(() =>
    window.localStorage.getItem("trafficmind.viewMode") === "3d" ? "3d" : "2d"
  );
  const [flying, setFlying] = useState(false);
  const flyMarkerRef = useRef<MapLibreMarker | null>(null);
  const flyFrameRef = useRef<number | null>(null);
  const [activeCategories, setActiveCategories] = useState<LandmarkCategory[]>(DEFAULT_LANDMARK_CATEGORIES);
  const [landmarkCounts, setLandmarkCounts] = useState<Partial<Record<LandmarkCategory, number>>>({});
  const [landmarksLoading, setLandmarksLoading] = useState(false);
  // A failed request must be visible. Showing "0 places" when the API is
  // unreachable reads like an empty map, which is a different fact.
  const [landmarkError, setLandmarkError] = useState("");
  const [nearestLandmarks, setNearestLandmarks] = useState<
    { id: number; name: string | null; category: LandmarkCategory; latitude: number; longitude: number; km: number }[]
  >([]);
  const activeCategoriesRef = useRef<LandmarkCategory[]>([]);
  // Set by the layer effect and called on every pan, so one code path owns the
  // current bounding box and the categories actually switched on.
  const loadLandmarksRef = useRef<() => void>(() => {});
  const landmarkRequestRef = useRef(0);
  // Popups are created inside the map's own effect, so the latest handler is
  // kept in a ref rather than becoming a dependency that rebuilds every layer.
  const useDestinationRef = useRef(onUseDestination);
  useEffect(() => {
    useDestinationRef.current = onUseDestination;
  }, [onUseDestination]);

  /** Re-fit the view to the chosen journey, animated, like a map's re-center button. */
  function fitToRoute() {
    const map = mapRef.current;
    const points = routeRef.current;
    if (!map || !points || points.length < 2) return;
    const bounds = new LngLatBounds();
    for (const point of points) bounds.extend(point);
    map.fitBounds(bounds, { padding: 48, duration: 400 });
  }

  function changeView(mode: "2d" | "3d") {
    setViewMode(mode);
    try {
      window.localStorage.setItem("trafficmind.viewMode", mode);
    } catch {
      // The toggle still works this session without a persisted preference.
    }
  }

  /**
   * 2D/3D is a camera question, not a data question: the same route, traffic
   * bands and landmarks are drawn either way. 3D adds real terrain from free
   * elevation tiles and tilts the camera, with the basemap's own building
   * extrusions visible once the view is close enough.
   */
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const applyView = () => {
      if (viewMode === "3d") {
        if (!map.getSource(TERRAIN_SOURCE_ID)) {
          map.addSource(TERRAIN_SOURCE_ID, {
            type: "raster-dem",
            tiles: TERRAIN_TILES,
            encoding: "terrarium",
            tileSize: 256,
            maxzoom: 15,
            attribution: TERRAIN_ATTRIBUTION
          });
        }
        map.setTerrain({ source: TERRAIN_SOURCE_ID, exaggeration: 1.3 });
        map.setMaxPitch(70);
        map.easeTo({ pitch: 55, bearing: -18, duration: 700 });
      } else {
        map.setTerrain(null);
        map.easeTo({ pitch: 0, bearing: 0, duration: 500 });
      }
    };

    if (map.isStyleLoaded()) applyView();
    else map.once("load", applyView);
  }, [viewMode]);

  /** Straight-line bearing from one coordinate to the next, for the fly-through. */
  function bearingBetween(from: [number, number], to: [number, number]): number {
    const averageLatitude = ((from[1] + to[1]) / 2) * (Math.PI / 180);
    const east = (to[0] - from[0]) * Math.cos(averageLatitude);
    const north = to[1] - from[1];
    return (Math.atan2(east, north) * 180) / Math.PI;
  }

  function stopFlyThrough() {
    if (flyFrameRef.current !== null) cancelAnimationFrame(flyFrameRef.current);
    flyFrameRef.current = null;
    flyMarkerRef.current?.remove();
    flyMarkerRef.current = null;
    setFlying(false);
  }

  /**
   * Drive the route in the third person: a marker runs along the geometry at a
   * steady pace while the camera follows behind it. It animates the route line
   * that is already on screen, so nothing is claimed about live conditions.
   */
  function startFlyThrough() {
    const map = mapRef.current;
    const line = routeRef.current;
    if (!map || !line || line.length < 2) return;
    if (flying) {
      stopFlyThrough();
      return;
    }
    if (viewMode !== "3d") changeView("3d");
    setFlying(true);

    const element = document.createElement("div");
    element.className = "map-pin map-pin-fly";
    const marker = new MapLibreMarker({ element, anchor: "center" }).setLngLat(line[0]).addTo(map);
    flyMarkerRef.current = marker;

    // Cumulative distance makes the marker travel at even speed instead of
    // rushing through closely spaced vertices.
    const cumulative: number[] = [0];
    for (let index = 1; index < line.length; index += 1) {
      const [previousLon, previousLat] = line[index - 1];
      const [lon, lat] = line[index];
      const stepLon = (lon - previousLon) * Math.cos((lat * Math.PI) / 180);
      cumulative.push(cumulative[index - 1] + Math.hypot(stepLon, lat - previousLat));
    }
    const total = cumulative[cumulative.length - 1];
    if (!(total > 0)) {
      stopFlyThrough();
      return;
    }

    const duration = 10_000;
    const started = performance.now();
    let segment = 1;

    const step = (now: number) => {
      const progress = Math.min(1, (now - started) / duration);
      const target = progress * total;
      while (segment < cumulative.length - 1 && cumulative[segment] < target) segment += 1;
      const previous = line[segment - 1];
      const next = line[segment] ?? line[line.length - 1];
      const span = cumulative[segment] - cumulative[segment - 1] || 1;
      const withinSegment = Math.max(0, Math.min(1, (target - cumulative[segment - 1]) / span));
      const position: [number, number] = [
        previous[0] + (next[0] - previous[0]) * withinSegment,
        previous[1] + (next[1] - previous[1]) * withinSegment
      ];
      marker.setLngLat(position);
      map.setCenter(position);
      map.setBearing(bearingBetween(previous, next));
      if (progress < 1) {
        flyFrameRef.current = requestAnimationFrame(step);
      } else {
        stopFlyThrough();
        fitToRoute();
      }
    };
    flyFrameRef.current = requestAnimationFrame(step);
  }

  // Landmarks: one GeoJSON source refetched for whatever the view currently
  // covers. Points come from the seeded places table, so switching a layer on
  // costs nothing upstream and cannot show a place that was never recorded.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    activeCategoriesRef.current = activeCategories;

    // MapLibre expressions are untyped arrays, so the paired category/colour
    // table is asserted rather than spelled out by hand.
    const colourByCategory = [
      "match",
      ["get", "category"],
      ...LANDMARK_CATEGORIES.flatMap((category) => [category, LANDMARK_STYLE[category].colour]),
      "#475569"
    ] as unknown as ExpressionSpecification;

    const openPopup = (event: { features?: { properties?: Record<string, unknown> }[]; lngLat: { lat: number; lng: number } }) => {
      const properties = event.features?.[0]?.properties ?? {};
      const category = String(properties.category ?? "") as LandmarkCategory;
      const name = properties.name ? String(properties.name) : null;
      const body = landmarkPopupBody(name, category);
      const popup = new MapLibrePopup({ closeButton: false, offset: 10 })
        .setLngLat([event.lngLat.lng, event.lngLat.lat])
        .setDOMContent(body)
        .addTo(map);
      // Routing needs a name to geocode; unnamed OSM features get no action.
      if (name && useDestinationRef.current) {
        const action = document.createElement("button");
        action.type = "button";
        action.className = "landmark-action";
        action.textContent = "Route here";
        action.addEventListener("click", () => {
          useDestinationRef.current?.(name);
          popup.remove();
        });
        body.append(action);
      }
    };

    const ensureLayers = () => {
      if (!map.getSource("landmarks")) {
        map.addSource("landmarks", {
          type: "geojson",
          data: { type: "FeatureCollection", features: [] }
        });
        map.addLayer({
          id: "landmarks-points",
          type: "circle",
          source: "landmarks",
          filter: ["!=", ["get", "category"], "bus_stop"],
          paint: {
            "circle-color": colourByCategory,
            "circle-radius": 5.5,
            "circle-stroke-color": "#ffffff",
            "circle-stroke-width": 1.6
          }
        });
        map.addLayer({
          id: "landmarks-bus-stops",
          type: "circle",
          source: "landmarks",
          minzoom: BUS_STOP_MIN_ZOOM,
          filter: ["==", ["get", "category"], "bus_stop"],
          paint: {
            "circle-color": colourByCategory,
            "circle-radius": 3.5,
            "circle-stroke-color": "#ffffff",
            "circle-stroke-width": 1.2
          }
        });

        for (const layerId of ["landmarks-points", "landmarks-bus-stops"]) {
          map.on("click", layerId, openPopup);
          map.on("mouseenter", layerId, () => {
            map.getCanvas().style.cursor = "pointer";
          });
          map.on("mouseleave", layerId, () => {
            map.getCanvas().style.cursor = "";
          });
        }
      }
      // Dots must never sit on top of the route ribbon.
      for (const id of ["route-casing", "route-line", "traffic"]) {
        if (map.getLayer(id)) map.moveLayer(id);
      }
    };

    const load = async () => {
      if (activeCategories.length === 0) {
        const idle = map.getSource<GeoJSONSource>("landmarks");
        idle?.setData({ type: "FeatureCollection", features: [] });
        setLandmarkCounts({});
        setLandmarkError("");
        return;
      }
      // A slow earlier response must not overwrite a newer view.
      const requestId = ++landmarkRequestRef.current;
      const bounds = map.getBounds();
      // Before the canvas has its final size the map can report a zero-area box,
      // which the API rightly refuses. Wait for the view to settle instead of
      // asking for nothing and showing "0 places".
      if (!bounds || bounds.getNorth() - bounds.getSouth() < 1e-6 || bounds.getEast() - bounds.getWest() < 1e-6) {
        window.setTimeout(() => {
          if (requestId === landmarkRequestRef.current) void load();
        }, 300);
        return;
      }
      setLandmarksLoading(true);
      const params = new URLSearchParams({
        south: bounds.getSouth().toFixed(5),
        west: bounds.getWest().toFixed(5),
        north: bounds.getNorth().toFixed(5),
        east: bounds.getEast().toFixed(5),
        categories: activeCategories.join(","),
        limit: String(LANDMARK_LIMIT_PER_CATEGORY)
      });
      try {
        const response = await fetch(`${apiBaseUrl}/api/v1/landmarks?${params.toString()}`);
        if (requestId !== landmarkRequestRef.current) return;
        if (!response.ok) {
          setLandmarkError(`The places service answered ${response.status}.`);
          return;
        }
        const data = (await response.json()) as {
          counts?: Record<string, number>;
          places: { id: number; name: string | null; category: string; latitude: number; longitude: number }[];
        };
        if (requestId !== landmarkRequestRef.current) return;
        setLandmarkError("");
        setLandmarkCounts(data.counts ?? {});
        // A short "nearest" list is useful on a phone, where tapping a 5px dot is
        // fiddly, and it gives the popup a DOM entry point as well as the canvas.
        const centre = map.getCenter();
        const withDistance = (data.places ?? []).map((place) => ({
          ...place,
          category: place.category as LandmarkCategory,
          km: distanceKm(centre.lat, centre.lng, place.latitude, place.longitude)
        }));
        setNearestLandmarks(
          withDistance
            .filter((place) => place.km < 3)
            .sort((a, b) => a.km - b.km)
            .slice(0, 3)
        );
        // Re-fetch the source here rather than trusting a captured handle: the
        // basemap style can be reloaded while a request is in flight.
        const source = map.getSource<GeoJSONSource>("landmarks");
        if (!source) return;
        source.setData({
          type: "FeatureCollection",
          features: (data.places ?? []).map((place) => ({
            type: "Feature" as const,
            properties: { name: place.name, category: place.category },
            geometry: { type: "Point" as const, coordinates: [place.longitude, place.latitude] }
          }))
        });
      } catch {
        // Still not fatal for the route, but it must not masquerade as "0 places".
        if (requestId === landmarkRequestRef.current) {
          setLandmarkError("The places service could not be reached.");
        }
      } finally {
        if (requestId === landmarkRequestRef.current) setLandmarksLoading(false);
      }
    };

    loadLandmarksRef.current = () => {
      void load();
    };

    const start = () => {
      ensureLayers();
      void load();
    };
    if (map.isStyleLoaded()) start();
    else map.once("load", start);
  }, [activeCategories, apiBaseUrl]);

  // Panning or zooming changes which places are on screen, so the visible set is
  // refreshed when the gesture ends rather than on every frame.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const onMoveEnd = () => {
      if (activeCategoriesRef.current.length > 0) loadLandmarksRef.current();
    };
    map.on("moveend", onMoveEnd);
    return () => {
      map.off("moveend", onMoveEnd);
    };
  }, []);

  function toggleCategory(category: LandmarkCategory) {
    setActiveCategories((current) =>
      current.includes(category) ? current.filter((item) => item !== category) : [...current, category]
    );
  }

  /** Centre a chosen landmark and open its popup, for the "nearest" list. */
  function focusLandmark(place: { latitude: number; longitude: number; name: string | null; category: LandmarkCategory }) {
    const map = mapRef.current;
    if (!map) return;
    map.easeTo({ center: [place.longitude, place.latitude], zoom: Math.max(map.getZoom(), 14) });
    new MapLibrePopup({ closeButton: false, offset: 10 })
      .setLngLat([place.longitude, place.latitude])
      .setDOMContent(landmarkPopupBody(place.name, place.category))
      .addTo(map);
  }

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new MapLibreMap({
      container: containerRef.current,
      style: styleUrl,
      center: NAIROBI_CENTER,
      zoom: 11,
      dragRotate: false,
      pitchWithRotate: false,
      attributionControl: false
    });
    map.addControl(new NavigationControl({ showCompass: true }), "bottom-right");
    map.addControl(new ScaleControl({ unit: "metric", maxWidth: 90 }), "bottom-left");
    map.addControl(new AttributionControl({ compact: true }), "bottom-right");
    map.touchZoomRotate.disableRotation();
    map.keyboard.disableRotation();

    map.on("load", () => {
      map.addSource("alternatives", { type: "geojson", data: lineCollection([]) });
      map.addSource("route", { type: "geojson", data: lineCollection([]) });
      map.addSource("traffic", { type: "geojson", data: lineCollection([]) });

      map.addLayer({
        id: "alt-casing",
        type: "line",
        source: "alternatives",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#ffffff", "line-width": 8 }
      });
      map.addLayer({
        id: "alt-line",
        type: "line",
        source: "alternatives",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": ALT_INNER_COLOUR, "line-width": 5 }
      });
      map.addLayer({
        id: "route-casing",
        type: "line",
        source: "route",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": ROUTE_CASING_COLOUR, "line-width": ROUTE_CASING_WIDTH, "line-opacity": 0.95 }
      });
      map.addLayer({
        id: "route-line",
        type: "line",
        source: "route",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": ROUTE_INNER_COLOUR, "line-width": ROUTE_INNER_WIDTH }
      });
      // Observed congestion paints over the route body, the way a traffic layer
      // colours the road itself. With no readings the route simply stays blue.
      map.addLayer({
        id: "traffic",
        type: "line",
        source: "traffic",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": congestionColour, "line-width": ROUTE_INNER_WIDTH, "line-opacity": delayOnlyOpacity }
      });

      // The chosen route must always sit above the alternatives, even when a
      // style reload or the basemap's own ordering shuffles them.
      map.moveLayer("route-casing");
      map.moveLayer("route-line");
      map.moveLayer("traffic");

      map.resize();
    });

    // The map panel is re-laid out when the phone tabs switch, so keep the
    // canvas in step with its container instead of trusting the first size.
    const observer = new ResizeObserver(() => map.resize());
    observer.observe(containerRef.current);
    mapRef.current = map;

    return () => {
      observer.disconnect();
      if (flyFrameRef.current !== null) cancelAnimationFrame(flyFrameRef.current);
      flyFrameRef.current = null;
      flyMarkerRef.current?.remove();
      flyMarkerRef.current = null;
      originMarkerRef.current?.remove();
      destinationMarkerRef.current?.remove();
      positionMarkerRef.current?.remove();
      originMarkerRef.current = null;
      destinationMarkerRef.current = null;
      positionMarkerRef.current = null;
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Route, alternatives and traffic geometry are pushed as GeoJSON so a data
  // refresh never rebuilds the map or resets the user's pan and zoom.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const apply = () => {
      const routeSource = map.getSource<GeoJSONSource>("route");
      const altSource = map.getSource<GeoJSONSource>("alternatives");
      const trafficSource = map.getSource<GeoJSONSource>("traffic");
      if (!routeSource || !altSource || !trafficSource) return;

      routeRef.current = routeCoordinates && routeCoordinates.length > 1 ? routeCoordinates : null;
      routeSource.setData(lineCollection(routeCoordinates && routeCoordinates.length > 1 ? [{ coordinates: routeCoordinates }] : []));
      altSource.setData(lineCollection(alternativeRoutes.map((coordinates) => ({ coordinates }))));
      trafficSource.setData(lineCollection(segmentColours.map((piece) => ({ coordinates: piece.coordinates, congestion: piece.congestion }))));

      const points: [number, number][] = routeCoordinates && routeCoordinates.length > 1
        ? routeCoordinates
        : [origin, destination]
            .filter((point): point is MapPoint => Boolean(point))
            .map((point): [number, number] => [point.longitude, point.latitude]);

      if (points.length > 1) {
        const bounds = new LngLatBounds();
        for (const point of points) bounds.extend(point);
        map.fitBounds(bounds, { padding: 48, duration: 0 });
      } else if (points.length === 1) {
        map.jumpTo({ center: points[0], zoom: 12 });
      }
    };

    // Sources appear when the style finishes loading. "idle" is the safety net
    // for the case where the load event fired before this effect subscribed,
    // which would otherwise leave the route invisible until the next refresh.
    if (map.getSource("route")) apply();
    else {
      map.once("load", apply);
      map.once("idle", apply);
    }
  }, [routeCoordinates, alternativeRoutes, origin, destination, segmentColours]);

  // Whole-network traffic comes from TomTom raster tiles served by our own API,
  // so the key stays server-side and a pan costs one tile per request instead
  // of one request per road. It sits under the route ribbon.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const apply = () => {
      const hasLayer = Boolean(map.getLayer("traffic-tiles"));
      if (trafficOverlay && !map.getSource("traffic-tiles")) {
        map.addSource("traffic-tiles", {
          type: "raster",
          tiles: [`${apiBaseUrl}/api/v1/traffic/tiles/{z}/{x}/{y}.png`],
          tileSize: 256,
          maxzoom: 18,
          attribution: "Traffic &copy; TomTom"
        });
        map.addLayer(
          {
            id: "traffic-tiles",
            type: "raster",
            source: "traffic-tiles",
            paint: { "raster-opacity": 0.85 }
          },
          map.getLayer("alt-casing") ? "alt-casing" : undefined
        );
        // Re-assert the drawing order: the overlay must never end up above the
        // route, whichever layer happened to exist when it was inserted.
        for (const id of ["alt-casing", "alt-line", "route-casing", "route-line", "traffic"]) {
          if (map.getLayer(id)) map.moveLayer(id);
        }
      } else if (!trafficOverlay && hasLayer) {
        map.removeLayer("traffic-tiles");
        if (map.getSource("traffic-tiles")) map.removeSource("traffic-tiles");
      }
    };

    if (map.isStyleLoaded()) apply();
    else {
      map.once("load", apply);
      map.once("idle", apply);
    }
  }, [trafficOverlay, apiBaseUrl]);

  // Markers are updated separately from the geometry, so moving one does not
  // redraw the route or re-fit the view.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    if (!origin) {
      originMarkerRef.current?.remove();
      originMarkerRef.current = null;
    } else if (originMarkerRef.current) {
      originMarkerRef.current.setLngLat([origin.longitude, origin.latitude]);
    } else {
      originMarkerRef.current = new MapLibreMarker({ element: markerElement(ORIGIN_SVG, "map-pin-origin"), anchor: "center" })
        .setLngLat([origin.longitude, origin.latitude])
        .addTo(map);
      originMarkerRef.current.getElement().title = `Origin: ${origin.name}`;
    }

    if (!destination) {
      destinationMarkerRef.current?.remove();
      destinationMarkerRef.current = null;
    } else if (destinationMarkerRef.current) {
      destinationMarkerRef.current.setLngLat([destination.longitude, destination.latitude]);
      destinationMarkerRef.current.getElement().title = `Destination: ${destination.name}`;
    } else {
      destinationMarkerRef.current = new MapLibreMarker({ element: markerElement(DESTINATION_SVG, "map-pin-destination"), anchor: "bottom" })
        .setLngLat([destination.longitude, destination.latitude])
        .addTo(map);
      destinationMarkerRef.current.getElement().title = `Destination: ${destination.name}`;
    }
  }, [origin, destination]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!currentPosition) {
      positionMarkerRef.current?.remove();
      positionMarkerRef.current = null;
      return;
    }
    const lngLat: [number, number] = [currentPosition.longitude, currentPosition.latitude];
    if (positionMarkerRef.current) {
      positionMarkerRef.current.setLngLat(lngLat);
    } else {
      const element = document.createElement("div");
      element.className = "map-pin map-pin-live";
      element.title = "Your live position";
      positionMarkerRef.current = new MapLibreMarker({ element, anchor: "center" }).setLngLat(lngLat).addTo(map);
    }
    map.panTo(lngLat);
  }, [currentPosition]);

  return (
    <>
      <div className="landmark-bar">
        <p className="eyebrow">SHOW ON MAP</p>
        <div className="landmark-chips">
          {LANDMARK_CATEGORIES.map((category) => {
            const active = activeCategories.includes(category);
            return (
              <button
                type="button"
                key={category}
                className={active ? "landmark-chip active" : "landmark-chip"}
                aria-pressed={active}
                onClick={() => toggleCategory(category)}
              >
                <span className="landmark-dot" style={{ background: LANDMARK_STYLE[category].colour }} />
                {LANDMARK_STYLE[category].label}
              </button>
            );
          })}
        </div>
        {activeCategories.length > 0 && landmarkError && (
          <small className="landmark-error" role="status">
            {landmarkError}{" "}
            <button type="button" className="landmark-retry" onClick={() => loadLandmarksRef.current()}>
              Retry
            </button>
          </small>
        )}
        {activeCategories.length > 0 && !landmarkError && (
          <small className="landmark-note">
            {activeCategories
              .map(
                (category) =>
                  `${LANDMARK_STYLE[category].label} ${
                    landmarksLoading ? "…" : (landmarkCounts[category] ?? 0)
                  }`
              )
              .join(" · ")}
            {" — in view. "}
            Places are mapped by OpenStreetMap, so a hospital here is not a hospital reporting
            capacity.
          </small>
        )}
        {nearestLandmarks.length > 0 && (
          <div className="landmark-nearest">
            <span className="eyebrow">NEAREST</span>
            {nearestLandmarks.map((place) => (
              <button
                type="button"
                key={place.id}
                className="landmark-near"
                onClick={() => focusLandmark(place)}
              >
                <span className="landmark-dot" style={{ background: LANDMARK_STYLE[place.category].colour }} />
                {place.name || LANDMARK_STYLE[place.category].label}
                <small>{place.km.toFixed(1)} km</small>
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="map-frame">
        <div
          className="map-container osm-map"
          ref={containerRef}
          role="application"
          aria-label="Route map of the selected journey, with live traffic colours where readings exist"
        />
        <div className="map-view-switch" role="group" aria-label="Map view">
          <button
            type="button"
            aria-pressed={viewMode === "2d"}
            className={viewMode === "2d" ? "active" : ""}
            onClick={() => changeView("2d")}
          >
            2D
          </button>
          <button
            type="button"
            aria-pressed={viewMode === "3d"}
            className={viewMode === "3d" ? "active" : ""}
            onClick={() => changeView("3d")}
          >
            3D
          </button>
        </div>
        {routeCoordinates && routeCoordinates.length > 1 && (
          <button type="button" className="map-show-route" onClick={fitToRoute}>
            Show route
          </button>
        )}
        {routeCoordinates && routeCoordinates.length > 1 && (
          <button type="button" className="map-fly-route" onClick={startFlyThrough}>
            {flying ? "Stop fly-through" : "Fly the route"}
          </button>
        )}
      </div>
      {(segmentColours.length > 0 || trafficOverlay) && (
        <div className="flow-legend">
          <p className="eyebrow">LIVE CONGESTION</p>
          <div className="flow-legend-items">
            <span className="flow-legend-item">
              <span className="flow-swatch" style={{ background: CONGESTION_STYLE.heavy.colour }} />
              {CONGESTION_STYLE.heavy.label}
            </span>
            <span className="flow-legend-item">
              <span className="flow-swatch" style={{ background: CONGESTION_STYLE.moderate.colour }} />
              {CONGESTION_STYLE.moderate.label}
            </span>
            <span className="flow-legend-item">
              <span className="flow-swatch" style={{ background: CONGESTION_STYLE.free_flow.colour }} />
              Flowing
            </span>
            <span className="flow-legend-item">
              <span className="flow-swatch" style={{ background: ROUTE_INNER_COLOUR }} />
              Your route
            </span>
          </div>
          <small>
            Shaded roads are TomTom's live traffic layer for every mapped road here. The indigo
            ribbon is your route; red or amber on it marks a measured delay, never a prediction.
          </small>
        </div>
      )}
    </>
  );
}
