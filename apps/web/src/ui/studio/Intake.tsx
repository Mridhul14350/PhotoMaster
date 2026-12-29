import { Camera, FolderOpen, ImagePlus, Upload } from "lucide-react";

/**
 * The studio before a photo is loaded: take one, upload one, use the sample or open a project.
 */
export function Intake({
  canCamera,
  dragging,
  busy,
  onChoose,
  onCamera,
  onSample,
  onOpenProject,
}: {
  canCamera: boolean;
  dragging: boolean;
  busy: boolean;
  onChoose(): void;
  onCamera(): void;
  onSample(): void;
  onOpenProject(): void;
}) {
  return (
    <section className={`intake${dragging ? " dragging" : ""}`} aria-label="Photo upload">
      <div className="intake-main">
        <div className="intake-illustration" aria-hidden="true">
          <div className="intake-photo intake-photo--back" />
          <div className="intake-photo intake-photo--front">
            <ImagePlus size={60} strokeWidth={1.5} />
          </div>
        </div>
        <h2 className="serif">Add a photo</h2>
        <p className="intake-lede">
          Choose a clear, recent photo to create your passport-size prints.
        </p>
        <div className="intake-actions">
          <button
            className="primary"
            disabled={busy}
            onClick={onChoose}
          >
            <Upload size={18} aria-hidden="true" /> Upload photo
          </button>
          {canCamera && (
            <button className="secondary" data-camera-opener disabled={busy} onClick={onCamera}>
              <Camera size={18} aria-hidden="true" /> Take photo
            </button>
          )}
        </div>
        <p className="intake-drop-hint">
          or drag and drop an image here, or paste from clipboard (Ctrl+V)
        </p>
        <p className="intake-format">JPG, PNG or WebP, up to 20 MB.</p>
        <p className="intake-extra">
          <button className="text-button" disabled={busy} onClick={onSample}>
            <ImagePlus size={18} aria-hidden="true" /> Try a sample
          </button>
          <button className="text-button" disabled={busy} onClick={onOpenProject}>
            <FolderOpen size={18} aria-hidden="true" /> Open a project
          </button>
        </p>
      </div>
    </section>
  );
}
