import { useEffect, useRef } from "react";
import * as L from "leaflet";
import "leaflet/dist/leaflet.css";

export type MapPoint = { name: string; latitude: number; longitude: number };

type Props = {
  origin: MapPoint | null;
  destination: MapPoint | null;
  /** GeoJSON LineString coordinates as [longitude, latitude] pairs. */
  routeCoordinates: [number, number][] | null;
  /** Live device position, updated by the browser as the vehicle moves. */
  currentPosition: { latitude: number; longitude: number } | null;
};

const NAIROBI_CENTER: L.LatLngTuple = [-1.2921, 36.8219];

function toLatLng([longitude, latitude]: [number, number]): L.LatLngTuple {
  return [latitude, longitude];
}

/** Interactive OpenStreetMap view rendered with Leaflet — no API key required. */
export default function OsmRouteMap({ origin, destination, routeCoordinates, currentPosition }: Props) {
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

    if (routeCoordinates && routeCoordinates.length > 1) {
      L.polyline(routeCoordinates.map(toLatLng), {
        color: "#20d6a0",
        weight: 5,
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
  }, [routeCoordinates, origin, destination]);

  return <div className="map-container osm-map" ref={containerRef} />;
}
