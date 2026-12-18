import { useRef, useState } from "react";

/** One COCO-SSD detection: pixel box, label and confidence. */
type Detection = { class: string; score: number; bbox: [number, number, number, number] };
type CocoModel = { detect: (input: HTMLCanvasElement) => Promise<Detection[]> };

// The detector and its weights are large, so they are loaded on first use and
// kept for the session rather than shipped with the main bundle.
let cachedModel: CocoModel | null = null;

const VEHICLE_CLASSES = ["car", "motorcycle", "bus", "truck", "bicycle"];
const MAX_IMAGE_WIDTH = 1024;

function loadImage(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => {
      URL.revokeObjectURL(url);
      resolve(image);
    };
    image.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error("That file is not an image this browser can read."));
    };
    image.src = url;
  });
}

/**
 * Count vehicles in a photo with a pretrained detector. It runs in the browser,
 * so the image never leaves the device, and it is labelled a demo because the
 * model has never been trained or validated on Kenyan roads.
 */
export default function VisionPanel() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [status, setStatus] = useState<"idle" | "loading" | "ready">("idle");
  const [error, setError] = useState("");
  const [counts, setCounts] = useState<{ label: string; count: number }[]>([]);
  const [personCount, setPersonCount] = useState(0);
  const [imageName, setImageName] = useState("");

  async function analyse(file: File) {
    if (!file.type.startsWith("image/")) {
      setError("Choose an image file (JPEG, PNG or WebP).");
      return;
    }
    if (file.size > 12 * 1024 * 1024) {
      setError("That photo is over 12 MB; pick a smaller one.");
      return;
    }
    setError("");
    setCounts([]);
    setPersonCount(0);
    setImageName(file.name);
    setStatus("loading");
    try {
      const image = await loadImage(file);
      const canvas = canvasRef.current;
      if (!canvas) throw new Error("The canvas could not be prepared.");
      const scale = Math.min(1, MAX_IMAGE_WIDTH / Math.max(1, image.naturalWidth));
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
      const context = canvas.getContext("2d");
      if (!context) throw new Error("2D drawing is unavailable in this browser.");
      context.drawImage(image, 0, 0, canvas.width, canvas.height);

      const tf = await import("@tensorflow/tfjs");
      await tf.ready();
      if (!cachedModel) {
        const coco = await import("@tensorflow-models/coco-ssd");
        cachedModel = (await coco.load({ base: "lite_mobilenet_v2" })) as unknown as CocoModel;
      }
      const detections = await cachedModel.detect(canvas);

      // Draw the boxes on the same canvas that was analysed, so a box always
      // lines up with the pixels it refers to.
      const lineWidth = Math.max(2, Math.round(canvas.width / 400));
      context.lineWidth = lineWidth;
      context.font = `${Math.max(12, Math.round(canvas.width / 55))}px system-ui, sans-serif`;
      context.textBaseline = "top";
      for (const detection of detections) {
        const [x, y, width, height] = detection.bbox;
        const colour = detection.class === "person" ? "#f59e0b" : "#20c99a";
        context.strokeStyle = colour;
        context.strokeRect(x, y, width, height);
        const label = `${detection.class} ${Math.round(detection.score * 100)}%`;
        const textWidth = context.measureText(label).width;
        const labelTop = Math.max(0, y - 18);
        context.fillStyle = "rgba(4, 20, 28, 0.85)";
        context.fillRect(x, labelTop, textWidth + 8, 18);
        context.fillStyle = "#eff8fa";
        context.fillText(label, x + 4, labelTop + 3);
      }

      const vehicleCounts = new Map<string, number>();
      let people = 0;
      for (const detection of detections) {
        if (detection.class === "person") {
          people += 1;
          continue;
        }
        if (!VEHICLE_CLASSES.includes(detection.class)) continue;
        vehicleCounts.set(detection.class, (vehicleCounts.get(detection.class) ?? 0) + 1);
      }
      setCounts(
        [...vehicleCounts.entries()]
          .sort((left, right) => right[1] - left[1])
          .map(([label, count]) => ({ label, count }))
      );
      setPersonCount(people);
      setStatus("ready");
    } catch (caught) {
      setStatus("idle");
      setError(
        caught instanceof Error
          ? caught.message
          : "The photo could not be analysed. The detector may be unreachable."
      );
    }
  }

  const vehicleTotal = counts.reduce((sum, item) => sum + item.count, 0);

  return (
    <div className="vision-panel">
      <p className="eyebrow">COMPUTER VISION <span className="demo-tag">PRETRAINED DEMO</span></p>
      <p className="muted vision-intro">
        Upload a road photo to count the vehicles a pretrained detector can see. The photo is read in
        this browser and never uploaded.
      </p>
      <input
        className="vision-file"
        type="file"
        accept="image/*"
        aria-label="Choose a road photo to analyse"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) void analyse(file);
          event.target.value = "";
        }}
      />
      {status === "loading" && (
        <p className="panel-status" role="status" aria-live="polite">
          <span className="spinner" aria-hidden="true" />
          Loading the detector and reading {imageName || "the photo"}…
        </p>
      )}
      {error && <p className="error-message">{error}</p>}
      <canvas ref={canvasRef} className="vision-canvas" hidden={!imageName} />
      {status === "ready" && (
        <div className="vision-results">
          <strong>
            {vehicleTotal} {vehicleTotal === 1 ? "vehicle" : "vehicles"}
            {personCount > 0 ? ` · ${personCount} ${personCount === 1 ? "person" : "people"}` : ""}
          </strong>
          {counts.length > 0 ? (
            <div className="vision-counts">
              {counts.map((item) => (
                <span className="vision-chip" key={item.label}>
                  {item.label} <strong>{item.count}</strong>
                </span>
              ))}
            </div>
          ) : (
            <small>No vehicle was detected in this frame. Try a closer or clearer photo.</small>
          )}
        </div>
      )}
      <p className="map-disclaimer">
        COCO-SSD (Apache-2.0), trained on general photography rather than Kenyan roads, so a blurred,
        distant or partly hidden vehicle is missed. Counts describe this one frame, not the road's live
        flow. The first photo downloads the model weights; if that download fails, the error appears
        above.
      </p>
    </div>
  );
}
