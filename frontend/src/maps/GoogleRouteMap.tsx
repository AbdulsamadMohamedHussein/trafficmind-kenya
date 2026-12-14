import { useEffect, useRef, useState } from "react";
import { loadGoogleMaps } from "../services/googleMaps";

export type MapPoint = { name: string; latitude: number; longitude: number };

type Props = {
  apiKey: string;
  origin: MapPoint | null;
  destination: MapPoint | null;
  /** GeoJSON LineString coordinates as [longitude, latitude] pairs. */
  routeCoordinates: [number, number][] | null;
};

const NAIROBI_CENTER = { lat: -1.2921, lng: 36.8219 };

function circleIcon(color: string): google.maps.Symbol {
  return {
    path: google.maps.SymbolPath.CIRCLE,
    fillColor: color,
    fillOpacity: 1,
    strokeColor: "#041b18",
    strokeWeight: 2,
    scale: 8
  };
}

export default function GoogleRouteMap({ apiKey, origin, destination, routeCoordinates }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<google.maps.Map | null>(null);
  const polylineRef = useRef<google.maps.Polyline | null>(null);
  const originMarkerRef = useRef<google.maps.Marker | null>(null);
  const destinationMarkerRef = useRef<google.maps.Marker | null>(null);
  const trafficLayerRef = useRef<google.maps.TrafficLayer | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [trafficOn, setTrafficOn] = useState(true);

  useEffect(() => {
    let cancelled = false;

    const onAuthFailure = () => {
      setError("Google Maps rejected the API key. Confirm that the Maps JavaScript API is enabled, billing is active and http://localhost:5173 is an allowed HTTP referrer.");
    };
    (window as unknown as { gm_authFailure?: () => void }).gm_authFailure = onAuthFailure;

    loadGoogleMaps(apiKey)
      .then(() => {
        if (cancelled || !containerRef.current) return;
        const map = new google.maps.Map(containerRef.current, {
          center: NAIROBI_CENTER,
          zoom: 11,
          mapTypeControl: false,
          streetViewControl: false,
          fullscreenControl: false
        });
        const trafficLayer = new google.maps.TrafficLayer();
        trafficLayer.setMap(map);
        trafficLayerRef.current = trafficLayer;
        mapRef.current = map;
        setReady(true);
      })
      .catch((caught: unknown) => {
        if (!cancelled) setError(caught instanceof Error ? caught.message : "Google Maps failed to load.");
      });

    return () => {
      cancelled = true;
      polylineRef.current?.setMap(null);
      originMarkerRef.current?.setMap(null);
      destinationMarkerRef.current?.setMap(null);
      trafficLayerRef.current?.setMap(null);
      polylineRef.current = null;
      originMarkerRef.current = null;
      destinationMarkerRef.current = null;
      trafficLayerRef.current = null;
      mapRef.current = null;
    };
  }, [apiKey]);

  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;

    if (routeCoordinates && routeCoordinates.length > 1) {
      const path = routeCoordinates.map(([longitude, latitude]) => ({ lat: latitude, lng: longitude }));
      polylineRef.current?.setMap(null);
      polylineRef.current = new google.maps.Polyline({ path, strokeColor: "#20d6a0", strokeOpacity: 0.95, strokeWeight: 5, map });
    } else {
      polylineRef.current?.setMap(null);
      polylineRef.current = null;
    }

    originMarkerRef.current?.setMap(null);
    destinationMarkerRef.current?.setMap(null);
    originMarkerRef.current = null;
    destinationMarkerRef.current = null;

    if (origin) {
      originMarkerRef.current = new google.maps.Marker({
        map,
        position: { lat: origin.latitude, lng: origin.longitude },
        title: `Origin: ${origin.name}`,
        icon: circleIcon("#20d6a0")
      });
    }
    if (destination) {
      destinationMarkerRef.current = new google.maps.Marker({
        map,
        position: { lat: destination.latitude, lng: destination.longitude },
        title: `Destination: ${destination.name}`,
        icon: circleIcon("#38bdf8")
      });
    }

    if (routeCoordinates && routeCoordinates.length > 1) {
      const bounds = new google.maps.LatLngBounds();
      routeCoordinates.forEach(([longitude, latitude]) => bounds.extend({ lat: latitude, lng: longitude }));
      map.fitBounds(bounds, { top: 60, right: 60, bottom: 60, left: 60 });
    } else if (origin && destination) {
      const bounds = new google.maps.LatLngBounds();
      bounds.extend({ lat: origin.latitude, lng: origin.longitude });
      bounds.extend({ lat: destination.latitude, lng: destination.longitude });
      map.fitBounds(bounds, { top: 80, right: 80, bottom: 80, left: 80 });
    }
  }, [ready, routeCoordinates, origin, destination]);

  useEffect(() => {
    if (!ready || !mapRef.current || !trafficLayerRef.current) return;
    trafficLayerRef.current.setMap(trafficOn ? mapRef.current : null);
  }, [ready, trafficOn]);

  if (error) {
    return (
      <div className="map-fallback">
        <p className="eyebrow">GOOGLE MAPS ERROR</p>
        <p>{error}</p>
      </div>
    );
  }

  return (
    <div className="map-stage">
      <div className="map-container" ref={containerRef} />
      {ready && (
        <button type="button" className="traffic-toggle" onClick={() => setTrafficOn((current) => !current)}>
          Traffic layer: {trafficOn ? "on" : "off"}
        </button>
      )}
    </div>
  );
}
