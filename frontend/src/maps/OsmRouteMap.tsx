import { useEffect, useRef } from "react";
import * as L from "leaflet";
import "leaflet/dist/leaflet.css";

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
};

const NAIROBI_CENTER: L.LatLngTuple = [-1.2921, 36.8219];

function toLatLng([longitude, latitude]: [number, number]): L.LatLngTuple {
  return [latitude, longitude];
}

/** Interactive OpenStreetMap view rendered with Leaflet — no API key required. */
export default function OsmRouteMap({ origin, destination, routeCoordinates, alternativeRoutes, currentPosition, segmentColours }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);
  const positionLayerRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, { center: NAIROBI_CENTER, zoom: 11 });
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors (ODbL)'
    }).addTo(map);
    layerRef.current = L.layerGroup().addTo(map);
    positionLayerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    window.requestAnimationFrame(() => map.invalidateSize());

    return () => {
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
      positionLayerRef.current = null;
    };
  }, []);

  // The live position is drawn on its own layer so a GPS update moves the marker
  // without redrawing the route or re-fitting the view to its bounds.
  useEffect(() => {
    const map = mapRef.current;
    const layer = positionLayerRef.current;
    if (!map || !layer) return;
    layer.clearLayers();
    if (!currentPosition) return;
    L.circleMarker([currentPosition.latitude, currentPosition.longitude], {
      radius: 9,
      color: "#041b18",
      weight: 2,
      fillColor: "#fbbf24",
      fillOpacity: 1
    })
      .bindTooltip("Your live position")
      .addTo(layer);
    map.panTo([currentPosition.latitude, currentPosition.longitude]);
  }, [currentPosition]);

  useEffect(() => {
    const map = mapRef.current;
    const layer = layerRef.current;
    if (!map || !layer) return;
    layer.clearLayers();

    // Unselected alternatives sit at the bottom so the chosen route reads first.
    for (const alternative of alternativeRoutes) {
      if (alternative.length < 2) continue;
      L.polyline(alternative.map(toLatLng), {
        color: "#7f9daa",
        weight: 3,
        opacity: 0.55,
        dashArray: "6 8"
      }).addTo(layer);
    }

    // Congestion bands are drawn wide and underneath, so the thin route line on
    // top still shows the path while the colour shows how busy it really is.
    for (const piece of segmentColours) {
      if (piece.coordinates.length < 2) continue;
      L.polyline(piece.coordinates.map(toLatLng), {
        color: CONGESTION_STYLE[piece.congestion].colour,
        weight: 9,
        opacity: 0.85
      }).addTo(layer);
    }

    if (routeCoordinates && routeCoordinates.length > 1) {
      L.polyline(routeCoordinates.map(toLatLng), {
        color: "#20d6a0",
        weight: segmentColours.length > 0 ? 2 : 5,
        opacity: 0.95
      }).addTo(layer);
    }
    if (origin) {
      L.circleMarker([origin.latitude, origin.longitude], {
        radius: 8,
        color: "#041b18",
        weight: 2,
        fillColor: "#20d6a0",
        fillOpacity: 1
      })
        .bindTooltip(`Origin: ${origin.name}`)
        .addTo(layer);
    }
    if (destination) {
      L.circleMarker([destination.latitude, destination.longitude], {
        radius: 8,
        color: "#041b18",
        weight: 2,
        fillColor: "#38bdf8",
        fillOpacity: 1
      })
        .bindTooltip(`Destination: ${destination.name}`)
        .addTo(layer);
    }

    if (routeCoordinates && routeCoordinates.length > 1) {
      map.fitBounds(L.latLngBounds(routeCoordinates.map(toLatLng)), { padding: [40, 40] });
    } else if (origin && destination) {
      map.fitBounds(
        L.latLngBounds(
          [origin.latitude, origin.longitude],
          [destination.latitude, destination.longitude]
        ),
        { padding: [60, 60] }
      );
    }
  }, [routeCoordinates, alternativeRoutes, origin, destination, segmentColours]);

  return (
    <>
      <div className="map-container osm-map" ref={containerRef} />
      {segmentColours.length > 0 && (
        <div className="flow-legend">
          <p className="eyebrow">LIVE CONGESTION</p>
          <div className="flow-legend-items">
            {(Object.keys(CONGESTION_STYLE) as CongestionLevel[]).map((level) => (
              <span className="flow-legend-item" key={level}>
                <span className="flow-swatch" style={{ background: CONGESTION_STYLE[level].colour }} />
                {CONGESTION_STYLE[level].label}
              </span>
            ))}
          </div>
          <small>Colours are live TomTom flow readings, not TrafficMind predictions.</small>
        </div>
      )}
    </>
  );
}
