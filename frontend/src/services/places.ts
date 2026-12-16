const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

export type PlaceSuggestion = {
  label: string;
  name: string;
  city: string | null;
  country: string | null;
  latitude: number;
  longitude: number;
};

type PlacesResponse = {
  query: string;
  count: number;
  results: PlaceSuggestion[];
  source: string;
};

/** Kenyan address suggestions from the backend Photon proxy. */
export async function searchPlaces(query: string, signal?: AbortSignal): Promise<PlaceSuggestion[]> {
  const response = await fetch(
    `${API_BASE}/api/v1/places/autocomplete?q=${encodeURIComponent(query)}&limit=5`,
    { signal }
  );
  if (!response.ok) throw new Error("Address search failed.");
  const data = (await response.json()) as PlacesResponse;
  return data.results;
}
