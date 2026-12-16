import { useEffect, useRef, useState } from "react";
import { loadGoogleMaps } from "../services/googleMaps";

type Option = {
  key: string;
  main: string;
  secondary: string;
  /** Full human-readable text, e.g. "Westlands, Nairobi, Kenya". */
  text: string;
};

type Props = {
  apiKey: string;
  label: string;
  value: string;
  placeholder?: string;
  onChange: (value: string) => void;
};

const DEBOUNCE_MS = 220;
const MIN_CHARS = 3;

/**
 * Address input backed by Google Places API (New) autocomplete.
 *
 * Selecting a suggestion writes the full formatted address into the field so the
 * backend geocoder receives an unambiguous string. No Place Details call is made
 * and no coordinates are carried, because routing resolves the address server-side.
 *
 * When no API key is present, or the Places library fails to load, the component
 * degrades to a plain text input so the journey planner keeps working.
 */
export default function PlaceAutocomplete({ apiKey, label, value, placeholder, onChange }: Props) {
  const [options, setOptions] = useState<Option[]>([]);
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [ready, setReady] = useState(false);
  const [notice, setNotice] = useState("");
  const requestSeq = useRef(0);
  const wrapperRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!apiKey) return;
    let cancelled = false;
    loadGoogleMaps(apiKey)
      .then(() => {
        if (!cancelled) setReady(true);
      })
      .catch(() => {
        if (!cancelled) setNotice("Places search unavailable. Type the address and submit instead.");
      });
    return () => {
      cancelled = true;
    };
  }, [apiKey]);

  useEffect(() => {
    function onDocumentMouseDown(event: MouseEvent) {
      if (!wrapperRef.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onDocumentMouseDown);
    return () => document.removeEventListener("mousedown", onDocumentMouseDown);
  }, []);

  useEffect(() => {
    if (!ready || !open) return;
    const input = value.trim();
    if (input.length < MIN_CHARS) {
      setOptions([]);
      return;
    }

    const seq = ++requestSeq.current;
    const timer = window.setTimeout(async () => {
      try {
        const { suggestions } = await google.maps.places.AutocompleteSuggestion.fetchAutocompleteSuggestions({
          input,
          includedRegionCodes: ["ke"]
        });
        if (seq !== requestSeq.current) return;
        setOptions(
          suggestions
            .filter((suggestion) => suggestion.placePrediction)
            .map((suggestion) => {
              const prediction = suggestion.placePrediction as google.maps.places.PlacePrediction;
              return {
                key: prediction.placeId,
                main: prediction.mainText?.text ?? prediction.text.text,
                secondary: prediction.secondaryText?.text ?? "",
                text: prediction.text.text
              };
            })
        );
        setActiveIndex(-1);
      } catch {
        if (seq !== requestSeq.current) return;
        setOptions([]);
        setNotice("Places search failed. Confirm Places API (New) is enabled and the key allows this site.");
      }
    }, DEBOUNCE_MS);

    return () => window.clearTimeout(timer);
  }, [value, ready, open]);

  function choose(option: Option) {
    onChange(option.text);
    setOptions([]);
    setOpen(false);
    setActiveIndex(-1);
  }

  function onKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (!open || options.length === 0) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((current) => (current + 1) % options.length);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((current) => (current - 1 + options.length) % options.length);
    } else if (event.key === "Enter" && activeIndex >= 0) {
      event.preventDefault();
      choose(options[activeIndex]);
    } else if (event.key === "Escape") {
      setOpen(false);
    }
  }

  const showOptions = open && options.length > 0;

  return (
    <div className="place-field" ref={wrapperRef}>
      <label>
        {label}
        <input
          value={value}
          placeholder={placeholder}
          onChange={(event) => {
            onChange(event.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKeyDown}
          autoComplete="off"
          role="combobox"
          aria-expanded={showOptions}
          aria-autocomplete="list"
          aria-controls="place-options"
          required
        />
      </label>
      {showOptions && (
        <ul className="place-options" id="place-options" role="listbox">
          {options.map((option, index) => (
            <li
              key={option.key}
              role="option"
              aria-selected={index === activeIndex}
              className={index === activeIndex ? "active" : undefined}
              onMouseDown={(event) => {
                event.preventDefault();
                choose(option);
              }}
            >
              <span>{option.main}</span>
              {option.secondary && <small>{option.secondary}</small>}
            </li>
          ))}
        </ul>
      )}
      {notice && <p className="place-notice">{notice}</p>}
    </div>
  );
}
