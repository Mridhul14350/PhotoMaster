import type { Crop, Landmarks } from "../../core/index";
import type { LoadedPhoto } from "../../browser/engine";
import { MAX_ZOOM } from "./Canvas";
import { Slider } from "./Slider";

/** Framing and head-position controls for people who want exact placement. */
export function AdjustPrecisely({
  photo,
  crop,
  landmarks,
  zoom,
  busy,
  onPosition,
  onLandmark,
  onApply,
  onZoom,
  onCommit,
}: {
  photo: LoadedPhoto;
  crop: Crop;
  landmarks: Landmarks;
  zoom: number;
  busy: boolean;
  onPosition(axis: "x" | "y", percent: number): void;
  onLandmark(key: keyof Landmarks, percent: number): void;
  onApply(): void;
  onZoom(zoom: number): void;
  onCommit(): void;
}) {
  return (
    <>
      <details className="tool-section adjust-frame">
        <summary>Frame &amp; position</summary>
        <p className="fine-print">Move, zoom and position the photo within the frame.</p>
        <Slider
          disabled={busy}
          label="Horizontal position"
          value={photo.width > crop.width ? (crop.x / (photo.width - crop.width)) * 100 : 50}
          onCommit={onCommit}
          onChange={(v) => onPosition("x", v)}
        />
        <Slider
          disabled={busy}
          label="Vertical position"
          value={photo.height > crop.height ? (crop.y / (photo.height - crop.height)) * 100 : 50}
          onCommit={onCommit}
          onChange={(v) => onPosition("y", v)}
        />
        <Slider
          disabled={busy}
          label="Zoom in frame"
          min={1}
          max={MAX_ZOOM}
          step={0.01}
          value={zoom}
          display={`${Math.round(zoom * 100)}%`}
          onCommit={onCommit}
          onChange={onZoom}
        />
        <button className="secondary small-button fit-button" disabled={busy} onClick={onApply}>
          Fit to these measurements
        </button>
      </details>
      <details className="tool-section adjust">
        <summary>Precise adjustment</summary>
        <p className="fine-print">
          Fine-tune head positions using measured landmarks in your original photo.
        </p>
        <Slider
          disabled={busy}
          label="Head centre"
          value={(landmarks.centerX / photo.width) * 100}
          onChange={(v) => onLandmark("centerX", v)}
        />
        <Slider
          disabled={busy}
          label="Crown from top"
          value={(landmarks.crownY / photo.height) * 100}
          onChange={(v) => onLandmark("crownY", v)}
        />
        <Slider
          disabled={busy}
          label="Eyes from top"
          value={(landmarks.eyesY / photo.height) * 100}
          onChange={(v) => onLandmark("eyesY", v)}
        />
        <Slider
          disabled={busy}
          label="Chin from top"
          value={(landmarks.chinY / photo.height) * 100}
          onChange={(v) => onLandmark("chinY", v)}
        />
        <p className="fine-print">Crown, eyes and chin stay in that order.</p>
      </details>
    </>
  );
}
