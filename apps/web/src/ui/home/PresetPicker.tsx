import { useId } from "react";
import { PRESETS } from "../../core/index";
import { eyeRange, headRange } from "./presetInfo";
import "./home.css";

export interface PresetPickerProps {
  /** Selected preset id. */
  value: string;
  onChange(presetId: string): void;
}

export function PresetPicker({ value, onChange }: PresetPickerProps) {
  const id = useId();
  const selectedPreset = PRESETS.find((preset) => preset.id === value);
  const head = selectedPreset && headRange(selectedPreset);
  const eye = selectedPreset && eyeRange(selectedPreset);
  const rule = [
    head && `Head ${head}`,
    eye && `Eye line ${eye}`,
  ].filter(Boolean).join(" · ");
  return (
    <div className="pp">
      <label className="pp-label" htmlFor={id}>
        Photo size
      </label>
      <select
        id={id}
        className="pp-select"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        {PRESETS.map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </select>
      {rule && <p className="pp-rule">{rule}</p>}
    </div>
  );
}
