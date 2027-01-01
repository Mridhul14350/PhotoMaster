import { getPaper } from "./presets.js";
import {
  PortraitError,
  type Crop,
  type Landmarks,
  type Paper,
  type Preset,
  type SheetLayout,
  type SheetOptions,
  type SheetStyle,
  type Issue,
} from "./types.js";
export function mmToPixels(mm: number, dpi = 300): number {
  return Math.round((mm * dpi) / 25.4);
}
export function mmToPoints(mm: number): number {
  return (mm * 72) / 25.4;
}
function positive(...values: number[]) {
  if (values.some((n) => !Number.isFinite(n) || n <= 0))
    throw new PortraitError(
      "INVALID_DIMENSIONS",
      "Dimensions must be positive finite numbers.",
    );
}
export function outputSize(preset: Preset, dpi = 300) {
  positive(preset.widthMm, preset.heightMm, dpi);
  if (dpi < 72 || dpi > 600 || preset.widthMm > 100 || preset.heightMm > 150)
    throw new PortraitError(
      "INVALID_DIMENSIONS",
      "Use 72–600 DPI and dimensions up to 100 × 150 mm.",
    );
  return {
    width: mmToPixels(preset.widthMm, dpi),
    height: mmToPixels(preset.heightMm, dpi),
    dpi,
  };
}
export function defaultCrop(
  imageWidth: number,
  imageHeight: number,
  preset: Preset,
): Crop {
  positive(imageWidth, imageHeight);
  if (preset.mode === "original")
    return { x: 0, y: 0, width: imageWidth, height: imageHeight };
  const ratio = preset.widthMm / preset.heightMm;
  const width = Math.min(imageWidth, imageHeight * ratio),
    height = width / ratio;
  return {
    x: Math.max(0, (imageWidth - width) / 2),
    y: Math.max(0, (imageHeight - height) / 2),
    width,
    height,
  };
}
export function clampCrop(
  crop: Crop,
  imageWidth: number,
  imageHeight: number,
): Crop {
  positive(imageWidth, imageHeight, crop.width, crop.height);
  if (!Number.isFinite(crop.x) || !Number.isFinite(crop.y))
    throw new PortraitError("INVALID_CROP", "Crop coordinates must be finite.");
  const scale = Math.min(1, imageWidth / crop.width, imageHeight / crop.height);
  const width = crop.width * scale,
    height = crop.height * scale;
  return {
    x: Math.max(0, Math.min(imageWidth - width, crop.x)),
    y: Math.max(0, Math.min(imageHeight - height, crop.y)),
    width,
    height,
  };
}
export function zoomCrop(
  crop: Crop,
  factor: number,
  imageWidth: number,
  imageHeight: number,
): Crop {
  positive(factor);
  const width = crop.width / factor,
    height = crop.height / factor;
  return clampCrop(
    {
      x: crop.x + (crop.width - width) / 2,
      y: crop.y + (crop.height - height) / 2,
      width,
      height,
    },
    imageWidth,
    imageHeight,
  );
}
/** True when the landmarks sit inside the photo with crown < eyes < chin (strict). */
export function landmarksValid(
  landmarks: Landmarks,
  imageWidth: number,
  imageHeight: number,
): boolean {
  const { centerX, crownY, chinY, eyesY } = landmarks;
  return (
    [centerX, crownY, chinY, eyesY].every(Number.isFinite) &&
    centerX >= 0 &&
    centerX <= imageWidth &&
    crownY >= 0 &&
    chinY <= imageHeight &&
    crownY < eyesY &&
    eyesY < chinY
  );
}
export const LANDMARK_ORDER_MESSAGE =
  "Place crown, eyes and chin in that order inside the photo, with the eyes strictly between crown and chin.";
const CENTRE_TOLERANCE_MM = 1.5;
const BAND_EPSILON_MM = 1e-6;
function headRange(preset: Preset): [number, number] {
  return [
    preset.headMinMm ?? preset.heightMm * 0.62,
    preset.headMaxMm ?? preset.heightMm * 0.78,
  ];
}
function eyeBandOf(preset: Preset): [number, number] | null {
  return preset.eyeMinMm !== undefined && preset.eyeMaxMm !== undefined
    ? [preset.eyeMinMm, preset.eyeMaxMm]
    : null;
}
export function cropFromLandmarks(
  imageWidth: number,
  imageHeight: number,
  preset: Preset,
  landmarks: Landmarks,
): Crop {
  positive(imageWidth, imageHeight);
  if (!landmarksValid(landmarks, imageWidth, imageHeight))
    throw new PortraitError("INVALID_LANDMARKS", LANDMARK_ORDER_MESSAGE);
  if (preset.mode === "original")
    return defaultCrop(imageWidth, imageHeight, preset);
  const { centerX, crownY, chinY, eyesY } = landmarks;
  const [headMin, headMax] = headRange(preset);
  const headMid = (headMin + headMax) / 2;
  const headPx = chinY - crownY;
  const eyeBand = eyeBandOf(preset);
  if (!eyeBand) {
    const height = (headPx * preset.heightMm) / headMid,
      width = (height * preset.widthMm) / preset.heightMm;
    return clampCrop(
      {
        x: centerX - width / 2,
        y: crownY - (height - headPx) * 0.4,
        width,
        height,
      },
      imageWidth,
      imageHeight,
    );
  }
  // Head size first: scan head sizes across the allowed range, nearest the midpoint first.
  // For each, put the eyes at the middle of the eye band, then clamp to the source.
  // Prefer a candidate whose eyes land in the band; among those, the head closest to the midpoint.
  const aspect = preset.widthMm / preset.heightMm;
  const maxHeight = Math.min(imageHeight, imageWidth / aspect);
  const eyeMid = (eyeBand[0] + eyeBand[1]) / 2;
  const steps = 20;
  const build = (height: number) => {
    const width = height * aspect;
    const x = Math.max(0, Math.min(imageWidth - width, centerX - width / 2));
    const wanted = eyesY + (eyeMid / preset.heightMm) * height - height;
    const y = Math.max(0, Math.min(imageHeight - height, wanted));
    const eyesMm = ((y + height - eyesY) / height) * preset.heightMm;
    const error =
      eyesMm < eyeBand[0]
        ? eyeBand[0] - eyesMm
        : eyesMm > eyeBand[1]
          ? eyesMm - eyeBand[1]
          : 0;
    return { crop: { x, y, width, height }, error };
  };
  let best: { crop: Crop; error: number; k: number } | undefined;
  for (let k = -steps; k <= steps; k++) {
    const headMm = headMid + (k * (headMax - headMin)) / 2 / steps;
    const height = (headPx * preset.heightMm) / headMm;
    if (height > maxHeight + 1e-9) continue;
    const c = { ...build(height), k: Math.abs(k) };
    const cIn = c.error <= BAND_EPSILON_MM;
    if (!best) {
      best = c;
      continue;
    }
    const bIn = best.error <= BAND_EPSILON_MM;
    const better =
      cIn !== bIn
        ? cIn
        : cIn
          ? c.k < best.k
          : c.error < best.error - BAND_EPSILON_MM ||
            (Math.abs(c.error - best.error) <= BAND_EPSILON_MM && c.k < best.k);
    if (better) best = c;
  }
  // Even the largest allowed head does not fit: use the biggest crop the source allows.
  const chosen = best ?? { ...build(maxHeight), k: 0 };
  return clampCrop(chosen.crop, imageWidth, imageHeight);
}
export function cropIssues(
  crop: Crop,
  width: number,
  height: number,
  preset: Preset,
  dpi = 300,
  landmarks?: Landmarks,
): Issue[] {
  const issues: Issue[] = [];
  if (
    ![crop.x, crop.y, crop.width, crop.height].every(Number.isFinite) ||
    crop.x < 0 ||
    crop.y < 0 ||
    crop.width <= 0 ||
    crop.height <= 0 ||
    crop.x + crop.width > width + 0.001 ||
    crop.y + crop.height > height + 0.001
  )
    issues.push({
      code: "INVALID_CROP",
      message: "Crop must remain inside the source photo.",
    });
  if (preset.mode !== "original") {
    if (
      Math.abs(crop.width / crop.height - preset.widthMm / preset.heightMm) >
      0.002
    )
      issues.push({
        code: "ASPECT_MISMATCH",
        message: "Crop proportions do not match this document.",
      });
    const size = outputSize(preset, dpi);
    if (crop.width + 0.01 < size.width || crop.height + 0.01 < size.height)
      issues.push({
        code: "LOW_RESOLUTION",
        message: `Use at least ${size.width} × ${size.height} source pixels inside the crop. We do not upscale.`,
      });
  }
  const eyeBand = eyeBandOf(preset);
  if (
    landmarks &&
    eyeBand &&
    preset.mode !== "original" &&
    crop.height > 0 &&
    [crop.y, crop.height, landmarks.eyesY].every(Number.isFinite)
  ) {
    const eyes = eyesFromBottom(crop, preset, landmarks);
    if (eyes < eyeBand[0] - BAND_EPSILON_MM || eyes > eyeBand[1] + BAND_EPSILON_MM)
      issues.push({
        code: "EYE_LINE",
        message: `Eyes are ${eyes.toFixed(1)} mm above the bottom edge; this document asks for ${eyeBand[0].toFixed(1)}–${eyeBand[1].toFixed(1)} mm.`,
      });
  }
  return issues;
}
function eyesFromBottom(crop: Crop, preset: Preset, landmarks: Landmarks) {
  return ((crop.y + crop.height - landmarks.eyesY) / crop.height) * preset.heightMm;
}
export function headMeasurement(
  crop: Crop,
  preset: Preset,
  landmarks: Landmarks,
) {
  const heightMm =
    ((landmarks.chinY - landmarks.crownY) / crop.height) * preset.heightMm;
  return {
    heightMm,
    inRange:
      preset.headMinMm === undefined || preset.headMaxMm === undefined
        ? null
        : heightMm >= preset.headMinMm && heightMm <= preset.headMaxMm,
    eyesFromBottomMm: eyesFromBottom(crop, preset, landmarks),
  };
}
export interface GuideBands {
  head?: { minMm: number; maxMm: number };
  eyesFromBottom?: { minMm: number; maxMm: number };
}
/** Head and eye-line bands from the preset's own data, for drawing spec guides. */
export function guideBands(preset: Preset): GuideBands {
  const bands: GuideBands = {};
  if (preset.headMinMm !== undefined && preset.headMaxMm !== undefined)
    bands.head = { minMm: preset.headMinMm, maxMm: preset.headMaxMm };
  if (preset.eyeMinMm !== undefined && preset.eyeMaxMm !== undefined)
    bands.eyesFromBottom = { minMm: preset.eyeMinMm, maxMm: preset.eyeMaxMm };
  return bands;
}
export interface MeasurementCheck {
  id: "head" | "eyes" | "centre" | "resolution";
  status: "pass" | "fail" | "unknown";
  valueMm?: number;
  minMm?: number;
  maxMm?: number;
  /** Effective pixels per inch of the source inside the crop (resolution check only). */
  ppi?: number;
  message: string;
}
const mm = (n: number) => `${n.toFixed(1)} mm`;
function rangeCheck(
  id: "head" | "eyes",
  label: string,
  value: number | undefined,
  min: number | undefined,
  max: number | undefined,
): MeasurementCheck {
  if (value === undefined || !Number.isFinite(value))
    return {
      id,
      status: "unknown",
      message: `${label} could not be measured: no face positions are set.`,
    };
  if (min === undefined || max === undefined)
    return {
      id,
      status: "unknown",
      valueMm: value,
      message: `${label} measures ${mm(value)}. This document gives no range for it.`,
    };
  const inside =
    value >= min - BAND_EPSILON_MM && value <= max + BAND_EPSILON_MM;
  return {
    id,
    status: inside ? "pass" : "fail",
    valueMm: value,
    minMm: min,
    maxMm: max,
    message: `${label} measures ${mm(value)}; the range for this document is ${mm(min)} to ${mm(max)}.`,
  };
}
/** Pure measurements of a crop against the preset. Facts only; the issuing authority decides acceptance. */
export function measurementChecks(
  preset: Preset,
  crop: Crop,
  landmarks: Landmarks | undefined,
  source: { width: number; height: number },
  dpi = 300,
): MeasurementCheck[] {
  const checks: MeasurementCheck[] = [];
  const known =
    preset.mode !== "original" &&
    landmarks !== undefined &&
    [crop.x, crop.y, crop.width, crop.height].every(Number.isFinite) &&
    crop.width > 0 &&
    crop.height > 0;
  const l = known ? landmarks : undefined;
  const head = l
    ? ((l.chinY - l.crownY) / crop.height) * preset.heightMm
    : undefined;
  const eyes = l ? eyesFromBottom(crop, preset, l) : undefined;
  checks.push(
    rangeCheck("head", "Head height", head, preset.headMinMm, preset.headMaxMm),
    rangeCheck(
      "eyes",
      "Eye line above the bottom edge",
      eyes,
      preset.eyeMinMm,
      preset.eyeMaxMm,
    ),
  );
  if (!l)
    checks.push({
      id: "centre",
      status: "unknown",
      message: "Centring could not be measured: no face positions are set.",
    });
  else {
    const offset = Math.abs(
      ((l.centerX - (crop.x + crop.width / 2)) / crop.width) * preset.widthMm,
    );
    checks.push({
      id: "centre",
      status: offset <= CENTRE_TOLERANCE_MM ? "pass" : "fail",
      valueMm: offset,
      minMm: 0,
      maxMm: CENTRE_TOLERANCE_MM,
      message: `The face centre is ${mm(offset)} from the middle of the photo; the tolerance used here is ${mm(CENTRE_TOLERANCE_MM)}.`,
    });
  }
  if (preset.mode === "original") {
    const { minWidth, minHeight } = preset;
    const has = minWidth !== undefined && minHeight !== undefined;
    checks.push({
      id: "resolution",
      status: !has
        ? "unknown"
        : source.width >= minWidth && source.height >= minHeight
          ? "pass"
          : "fail",
      message: has
        ? `The photo is ${source.width} × ${source.height} pixels; this destination asks for at least ${minWidth} × ${minHeight}.`
        : `The photo is ${source.width} × ${source.height} pixels and is exported unchanged.`,
    });
    return checks;
  }
  const inside =
    crop.x >= 0 &&
    crop.y >= 0 &&
    crop.x + crop.width <= source.width + 0.001 &&
    crop.y + crop.height <= source.height + 0.001;
  const ppi = (crop.width * 25.4) / preset.widthMm;
  const enough =
    crop.width + 0.01 >= mmToPixels(preset.widthMm, dpi) &&
    crop.height + 0.01 >= mmToPixels(preset.heightMm, dpi);
  checks.push({
    id: "resolution",
    status: inside && enough ? "pass" : "fail",
    ppi,
    message: !inside
      ? "The crop reaches outside the source photo."
      : enough
        ? `The crop holds ${Math.round(ppi)} pixels per inch at print size; ${dpi} were chosen.`
        : `The crop holds ${Math.round(ppi)} pixels per inch at print size; ${dpi} are needed without enlarging the photo.`,
  });
  return checks;
}
interface Grid {
  columns: number;
  rows: number;
  gap: number;
  margin: number;
}
/** Largest white border around each photo, in millimetres. */
export const MAX_SHEET_BORDER_MM = 10;
/** Grid of cells that fit the page. A cell is the photo plus its border on every side. */
function gridFor(
  pageWidth: number,
  pageHeight: number,
  cell: { width: number; height: number },
  style: SheetStyle,
  dpi: number,
): Grid | null {
  const margin = style === "edge-to-edge" ? 0 : mmToPixels(3, dpi),
    gap = margin;
  const columns = Math.floor(
      (pageWidth - 2 * margin + gap) / (cell.width + gap),
    ),
    rows = Math.floor((pageHeight - 2 * margin + gap) / (cell.height + gap));
  return columns < 1 || rows < 1 ? null : { columns, rows, gap, margin };
}
/** Runs of consecutive indices where `on` holds, as [start, end) pairs. */
function runs(length: number, on: (i: number) => boolean): [number, number][] {
  const out: [number, number][] = [];
  let start = -1;
  for (let i = 0; i <= length; i++) {
    const hit = i < length && on(i);
    if (hit && start < 0) start = i;
    else if (!hit && start >= 0) {
      out.push([start, i]);
      start = -1;
    }
  }
  return out;
}
interface GridGeometry {
  columns: number;
  rows: number;
  count: number;
  /** Top-left of the first cell. */
  x0: number;
  y0: number;
  /** Distance from one cell to the next: cell size plus gap. */
  pitchX: number;
  pitchY: number;
  cellWidth: number;
  cellHeight: number;
  gap: number;
  pageWidth: number;
  pageHeight: number;
}
/**
 * Straight lines along the grid, centred in the gap between cells (on the shared edge when there is no
 * gap). "shared" keeps only edges between two photos, for guides. "bounding" keeps every edge that touches
 * a photo, outer sides included, so each side that needs cutting is marked. Lines on the paper's own edge
 * are dropped, and a partly filled grid only gets lines where its photos are.
 */
function gridLines(
  g: GridGeometry,
  mode: "shared" | "bounding",
): SheetLayout["cutMarks"] {
  const filled = (row: number, col: number) =>
    row >= 0 &&
    col >= 0 &&
    row < g.rows &&
    col < g.columns &&
    row * g.columns + col < g.count;
  const touch = (a: boolean, b: boolean) => (mode === "shared" ? a && b : a || b);
  const eps = 1e-6;
  const lines: SheetLayout["cutMarks"] = [];
  for (let col = 0; col <= g.columns; col++) {
    const x = g.x0 + col * g.pitchX - g.gap / 2;
    if (x <= eps || x >= g.pageWidth - eps) continue;
    for (const [r0, r1] of runs(g.rows, (row) => touch(filled(row, col - 1), filled(row, col))))
      lines.push({
        x1: x,
        y1: g.y0 + r0 * g.pitchY,
        x2: x,
        y2: g.y0 + (r1 - 1) * g.pitchY + g.cellHeight,
      });
  }
  for (let row = 0; row <= g.rows; row++) {
    const y = g.y0 + row * g.pitchY - g.gap / 2;
    if (y <= eps || y >= g.pageHeight - eps) continue;
    for (const [c0, c1] of runs(g.columns, (col) => touch(filled(row - 1, col), filled(row, col))))
      lines.push({
        x1: g.x0 + c0 * g.pitchX,
        y1: y,
        x2: g.x0 + (c1 - 1) * g.pitchX + g.cellWidth,
        y2: y,
      });
  }
  return lines;
}
/**
 * Lay photos out on paper. Style defaults to edge-to-edge on 4x6 (photo-lab prints) and cut marks on
 * every other paper (home printer margins); orientation defaults to "auto", the paper direction that
 * holds more photos (ties go to portrait). Every paper is defined portrait; landscape swaps its sides.
 * `photos` defaults to as many as fit and larger values are clamped to that; `fill` defaults to centred.
 */
export function layoutSheet(
  preset: Preset,
  paper: Paper | string,
  dpi = 300,
  options: SheetOptions = {},
): SheetLayout {
  if (preset.mode === "original")
    throw new PortraitError(
      "ORIGINAL_ONLY",
      "Original digital photos cannot be laid out on a print sheet.",
    );
  const p = typeof paper === "string" ? getPaper(paper) : paper;
  const style: SheetStyle =
    options.style ?? (p.id === "4x6" ? "edge-to-edge" : "cut-marks");
  const wanted = options.orientation ?? "auto";
  if (!["cut-marks", "edge-to-edge"].includes(style))
    throw new PortraitError(
      "INVALID_SHEET_STYLE",
      "Sheet style must be cut-marks or edge-to-edge.",
    );
  if (!["auto", "portrait", "landscape"].includes(wanted))
    throw new PortraitError(
      "INVALID_SHEET_ORIENTATION",
      "Sheet orientation must be auto, portrait or landscape.",
    );
  const photo = outputSize(preset, dpi);
  // Each photo has a white border on every side, outside its exact size, so a cell is larger than the photo.
  const border = options.borderMm ?? 0;
  if (!Number.isFinite(border) || border < 0 || border > MAX_SHEET_BORDER_MM)
    throw new PortraitError(
      "INVALID_SHEET_BORDER",
      `Border must be between 0 and ${MAX_SHEET_BORDER_MM} mm.`,
    );
  const borderPx = mmToPixels(border, dpi);
  const cell = {
    width: photo.width + 2 * borderPx,
    height: photo.height + 2 * borderPx,
  };
  const short = Math.min(p.widthMm, p.heightMm),
    long = Math.max(p.widthMm, p.heightMm);
  const candidate = (orientation: "portrait" | "landscape") => {
    const widthMm = orientation === "portrait" ? short : long,
      heightMm = orientation === "portrait" ? long : short;
    const width = mmToPixels(widthMm, dpi),
      height = mmToPixels(heightMm, dpi);
    const grid = gridFor(width, height, cell, style, dpi);
    return { orientation, widthMm, heightMm, width, height, grid };
  };
  const portrait = candidate("portrait"),
    landscape = candidate("landscape");
  const count = (c: typeof portrait) =>
    c.grid ? c.grid.columns * c.grid.rows : 0;
  const chosen =
    wanted === "portrait"
      ? portrait
      : wanted === "landscape"
        ? landscape
        : count(landscape) > count(portrait)
          ? landscape
          : portrait;
  const { grid, width, height } = chosen;
  if (!grid)
    throw new PortraitError(
      "PAPER_TOO_SMALL",
      style === "edge-to-edge"
        ? "This photo does not fit on the selected paper."
        : "This photo does not fit on the selected paper with print margins.",
    );
  if (
    options.photos !== undefined &&
    (!Number.isInteger(options.photos) || options.photos < 1)
  )
    throw new PortraitError(
      "INVALID_SHEET_PHOTOS",
      "Photos on the sheet must be a whole number of 1 or more.",
    );
  const fill = options.fill ?? "centred";
  if (!["centred", "corner"].includes(fill))
    throw new PortraitError(
      "INVALID_SHEET_FILL",
      "Sheet fill must be centred or corner.",
    );
  // Photos fill the grid row by row from its first cell. Fewer photos use the fewest rows that hold
  // them (one row when there are fewer photos than columns); photo size never changes.
  const { gap } = grid;
  const capacity = grid.columns * grid.rows;
  const photoCount = Math.min(options.photos ?? capacity, capacity);
  const columns = Math.min(grid.columns, photoCount),
    rows = Math.ceil(photoCount / columns);
  const blockWidth = columns * cell.width + (columns - 1) * gap,
    blockHeight = rows * cell.height + (rows - 1) * gap;
  const startX =
      fill === "corner" ? grid.margin : Math.round((width - blockWidth) / 2),
    startY =
      fill === "corner" ? grid.margin : Math.round((height - blockHeight) / 2);
  const placements: Crop[] = [];
  for (let i = 0; i < photoCount; i++) {
    const row = Math.floor(i / columns),
      col = i % columns;
    placements.push({
      x: startX + col * (cell.width + gap) + borderPx,
      y: startY + row * (cell.height + gap) + borderPx,
      width: photo.width,
      height: photo.height,
    });
  }
  // Grid of cells for guides and separators. Guides (edge-to-edge, no separator) sit on shared edges;
  // separators sit on every side that touches a photo, outer sides included, centred in the gap.
  const geometry: GridGeometry = {
    columns,
    rows,
    count: photoCount,
    x0: startX,
    y0: startY,
    pitchX: cell.width + gap,
    pitchY: cell.height + gap,
    cellWidth: cell.width,
    cellHeight: cell.height,
    gap,
    pageWidth: width,
    pageHeight: height,
  };
  const round = (lines: SheetLayout["cutMarks"]) =>
    lines.map((m) => ({
      x1: Math.round(m.x1),
      y1: Math.round(m.y1),
      x2: Math.round(m.x2),
      y2: Math.round(m.y2),
    }));
  const cutMarks: SheetLayout["cutMarks"] = [];
  if (style === "edge-to-edge") {
    if (!options.separator) cutMarks.push(...round(gridLines(geometry, "shared")));
  } else {
    const offset = Math.max(1, mmToPixels(0.3, dpi)),
      length = Math.max(2, mmToPixels(0.9, dpi));
    // Corner marks sit on the cell corners, the cut line for a photo with its border.
    for (const placement of placements) {
      const left = placement.x - borderPx,
        top = placement.y - borderPx,
        right = left + cell.width,
        bottom = top + cell.height;
      for (const cornerX of [left, right])
        for (const cornerY of [top, bottom]) {
          const sx = cornerX === left ? -1 : 1,
            sy = cornerY === top ? -1 : 1;
          cutMarks.push(
            {
              x1: cornerX + sx * offset,
              y1: cornerY,
              x2: cornerX + sx * (offset + length),
              y2: cornerY,
            },
            {
              x1: cornerX,
              y1: cornerY + sy * offset,
              x2: cornerX,
              y2: cornerY + sy * (offset + length),
            },
          );
        }
    }
  }
  return {
    width,
    height,
    dpi,
    widthMm: chosen.widthMm,
    heightMm: chosen.heightMm,
    placements,
    cutMarks,
    separators: options.separator
      ? round(gridLines(geometry, "bounding"))
      : [],
    borderMm: border,
    fill,
    columns,
    rows,
    orientation: chosen.orientation,
    style,
  };
}
export interface SheetMm {
  /** Photo positions on the page in millimetres from the top-left corner, at the preset's exact size. */
  placements: Crop[];
  /** Corner cut marks, or edge-to-edge guides when the separator is off. */
  marks: SheetLayout["cutMarks"];
  /** Dotted separator lines in millimetres; empty unless the separator is on. */
  separators: SheetLayout["cutMarks"];
}
/**
 * The layout in physical millimetres, for vector output (PDF). Cut-marks sheets keep the pixel
 * positions (their 3 mm gaps absorb pixel rounding). Edge-to-edge sheets are re-tiled at the preset's
 * exact size, because a 35 mm photo is 413.4 px: pixel pitch would make neighbouring photos overlap
 * by a few hundredths of a millimetre, while exact millimetres tile with no overlap and no gap.
 */
export function sheetMm(layout: SheetLayout, preset: Preset): SheetMm {
  const perPx = 25.4 / layout.dpi;
  const scale = (lines: SheetLayout["cutMarks"]) =>
    lines.map((m) => ({
      x1: m.x1 * perPx,
      y1: m.y1 * perPx,
      x2: m.x2 * perPx,
      y2: m.y2 * perPx,
    }));
  if (layout.style !== "edge-to-edge")
    return {
      placements: layout.placements.map((p) => ({
        x: p.x * perPx,
        y: p.y * perPx,
        width: preset.widthMm,
        height: preset.heightMm,
      })),
      marks: scale(layout.cutMarks),
      separators: scale(layout.separators),
    };
  // Each cell is the preset size plus the border on every side. The block sits exactly where the
  // layout put it (corner or centred), computed in millimetres so it stays on the page.
  const border = layout.borderMm,
    cellW = preset.widthMm + 2 * border,
    cellH = preset.heightMm + 2 * border;
  const x0 =
      layout.fill === "corner"
        ? 0
        : Math.max(0, (layout.widthMm - layout.columns * cellW) / 2),
    y0 =
      layout.fill === "corner"
        ? 0
        : Math.max(0, (layout.heightMm - layout.rows * cellH) / 2);
  const placements: Crop[] = layout.placements.map((_, i) => {
    const row = Math.floor(i / layout.columns),
      col = i % layout.columns;
    return {
      x: x0 + col * cellW + border,
      y: y0 + row * cellH + border,
      width: preset.widthMm,
      height: preset.heightMm,
    };
  });
  // Same grid in millimetres. Separators mark every side that touches a photo; guides sit on shared edges.
  const grid: GridGeometry = {
    columns: layout.columns,
    rows: layout.rows,
    count: layout.placements.length,
    x0,
    y0,
    pitchX: cellW,
    pitchY: cellH,
    cellWidth: cellW,
    cellHeight: cellH,
    gap: 0,
    pageWidth: layout.widthMm,
    pageHeight: layout.heightMm,
  };
  const separated = layout.separators.length > 0;
  return {
    placements,
    marks: separated ? [] : gridLines(grid, "shared"),
    separators: separated ? gridLines(grid, "bounding") : [],
  };
}
