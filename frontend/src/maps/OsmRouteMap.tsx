import { useEffect, useRef } from "react";
import {
  AttributionControl,
  LngLatBounds,
  Map as MapLibreMap,
  Marker as MapLibreMarker,
  NavigationControl,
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

/** Key-free vector basemap (OpenStreetMap data via OpenFreeMap). */
const DEFAULT_BASEMAP_STYLE_URL = "https://tiles.openfreemap.org/styles/liberty";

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
export default function OsmRouteMap({ origin, destination, routeCoordinates, alternativeRoutes, currentPosition, segmentColours, apiBaseUrl, trafficOverlay, styleUrl = DEFAULT_BASEMAP_STYLE_URL }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const originMarkerRef = useRef<MapLibreMarker | null>(null);
  const destinationMarkerRef = useRef<MapLibreMarker | null>(null);
  const positionMarkerRef = useRef<MapLibreMarker | null>(null);
  // The latest route geometry, so the "Show route" button can re-centre the
  // view even after the user has panned or zoomed somewhere else.
  const routeRef = useRef<[number, number][] | null>(null);

  /** Re-fit the view to the chosen journey, animated, like a map's re-center button. */
  function fitToRoute() {
    const map = mapRef.current;
    const points = routeRef.current;
    if (!map || !points || points.length < 2) return;
    const bounds = new LngLatBounds();
    for (const point of points) bounds.extend(point);
    map.fitBounds(bounds, { padding: 48, duration: 400 });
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
    map.addControl(new NavigationControl({ showCompass: false }), "bottom-right");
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
      <div className="map-frame">
        <div
          className="map-container osm-map"
          ref={containerRef}
          role="application"
          aria-label="Route map of the selected journey, with live traffic colours where readings exist"
        />
        {routeCoordinates && routeCoordinates.length > 1 && (
          <button type="button" className="map-show-route" onClick={fitToRoute}>
            Show route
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
