import { PortraitError, type Preset, type Paper } from "./types.js";

const EDITING_POLICY =
  "Crop and size only. Preserve natural appearance; no retouching or background replacement by default.";

/**
 * One preset per print size. Each carries one standard head (and, for 2 × 2 in, eye-line) rule that
 * the studio checks against; the rule is the most common published range for that size.
 */
export const PRESETS: Preset[] = [
  {
    id: "35x45",
    name: "35 × 45 mm",
    widthMm: 35,
    heightMm: 45,
    headMinMm: 32,
    headMaxMm: 36,
    backgroundEdit: "unspecified",
    mode: "print",
    editingPolicy: EDITING_POLICY,
  },
  {
    id: "50x70",
    name: "50 × 70 mm",
    widthMm: 50,
    heightMm: 70,
    headMinMm: 31,
    headMaxMm: 36,
    backgroundEdit: "unspecified",
    mode: "print",
    editingPolicy: EDITING_POLICY,
  },
  {
    id: "33x48",
    name: "33 × 48 mm",
    widthMm: 33,
    heightMm: 48,
    headMinMm: 28,
    headMaxMm: 33,
    backgroundEdit: "unspecified",
    mode: "print",
    editingPolicy: EDITING_POLICY,
  },
  {
    id: "51x51",
    name: "51 × 51 mm",
    widthMm: 51,
    heightMm: 51,
    headMinMm: 35,
    headMaxMm: 40,
    backgroundEdit: "unspecified",
    mode: "print",
    editingPolicy: EDITING_POLICY,
  },
  {
    id: "2x2",
    name: "2 × 2 in (50.8 × 50.8 mm)",
    widthMm: 50.8,
    heightMm: 50.8,
    headMinMm: 25.4, // 1 in
    headMaxMm: 34.925, // 1 3/8 in
    eyeMinMm: 28.575, // 1 1/8 in from the bottom of the photo
    eyeMaxMm: 34.925, // 1 3/8 in from the bottom of the photo
    backgroundEdit: "unspecified",
    mode: "print",
    editingPolicy: EDITING_POLICY,
  },
];
export const PAPERS: Paper[] = [
  { id: "4x6", name: "4 × 6 in", widthMm: 101.6, heightMm: 152.4 },
  { id: "5x7", name: "5 × 7 in", widthMm: 127, heightMm: 177.8 },
  { id: "a4", name: "A4", widthMm: 210, heightMm: 297 },
  { id: "letter", name: "US Letter", widthMm: 215.9, heightMm: 279.4 },
];
export function getPreset(id: string): Preset {
  const item = PRESETS.find((p) => p.id === id);
  if (!item) throw new PortraitError("INVALID_PRESET", "Unknown photo preset.");
  return { ...item };
}
export function getPaper(id: string): Paper {
  const item = PAPERS.find((p) => p.id === id);
  if (!item) throw new PortraitError("INVALID_PAPER", "Unknown paper format.");
  return { ...item };
}
