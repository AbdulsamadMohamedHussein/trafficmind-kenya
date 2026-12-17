import { useEffect, useId, useRef, useState } from "react";
import { searchPlaces } from "../services/places";
import type { PlaceSuggestion } from "../services/places";

type Props = {
  label: string;
  value: string;
  placeholder?: string;
  onChange: (value: string) => void;
  /** Optional stops may stay empty; origin and destination may not. */
  required?: boolean;
};

const DEBOUNCE_MS = 250;
// Suggestions start on the first character, not after a whole word is typed.
const MIN_CHARS = 1;

/**
 * Address input with Kenyan place suggestions.
 *
 * Suggestions come from the backend's Photon (OpenStreetMap) proxy, so no Google
 * API key or billing account is needed. Selecting a suggestion writes its full
 * label (e.g. "Westlands, Nairobi, Kenya") into the field, which the backend
 * geocoder then resolves when the journey is submitted.
 */
export default function PlaceAutocomplete({ label, value, placeholder, onChange, required = true }: Props) {
  const [options, setOptions] = useState<PlaceSuggestion[]>([]);
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [notice, setNotice] = useState("");
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  // Several of these inputs can share a page, so each listbox needs its own id.
  const optionsId = `place-options-${useId().replace(/:/g, "")}`;

  useEffect(() => {
    function onDocumentMouseDown(event: MouseEvent) {
      if (!wrapperRef.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onDocumentMouseDown);
    return () => document.removeEventListener("mousedown", onDocumentMouseDown);
  }, []);

  useEffect(() => {
    if (!open) return;
    const input = value.trim();
    if (input.length < MIN_CHARS) {
      setOptions([]);
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const results = await searchPlaces(input, controller.signal);
        setOptions(results);
        setActiveIndex(-1);
        setNotice("");
      } catch {
        if (controller.signal.aborted) return;
        setOptions([]);
        setNotice("Address search is unavailable right now. Type the address and submit instead.");
      }
    }, DEBOUNCE_MS);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [value, open]);

  function choose(option: PlaceSuggestion) {
    onChange(option.label);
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
          aria-controls={optionsId}
          required={required}
        />
      </label>
      {showOptions && (
        <ul className="place-options" id={optionsId} role="listbox">
          {options.map((option, index) => {
            const detail = [option.city, option.country].filter(Boolean).join(", ");
            return (
              <li
                key={`${option.label}-${option.latitude}-${option.longitude}`}
                role="option"
                aria-selected={index === activeIndex}
                className={index === activeIndex ? "active" : undefined}
                onMouseDown={(event) => {
                  event.preventDefault();
                  choose(option);
                }}
              >
                <span>{option.name}</span>
                {detail && <small>{detail}</small>}
              </li>
            );
          })}
        </ul>
      )}
      {notice && <p className="place-notice">{notice}</p>}
    </div>
  );
}
