let loadPromise: Promise<void> | null = null;

/**
 * Loads the Google Maps JavaScript API once for the whole application.
 * The browser key is supplied through VITE_GOOGLE_MAPS_API_KEY and must be
 * restricted by HTTP referrer in Google Cloud Console.
 */
export function loadGoogleMaps(apiKey: string): Promise<void> {
  if (typeof window !== "undefined" && window.google?.maps) return Promise.resolve();
  if (loadPromise) return loadPromise;

  loadPromise = new Promise<void>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}&libraries=places&v=weekly`;
    script.async = true;
    script.defer = true;
    script.onload = () => resolve();
    script.onerror = () => {
      loadPromise = null;
      reject(new Error("The Google Maps JavaScript API could not be loaded. Check your network connection, API key and browser restrictions."));
    };
    document.head.appendChild(script);
  });

  return loadPromise;
}
