// Text and number helpers for the size pages. The pages are English only. Every number comes from
// PRESETS and PAPERS in the core, so the words always match the data.
import { SITE_URL } from "../../config";
import { layoutSheet } from "../../core/geometry";
import type { Preset } from "../../core/types";

/** Last change to a size's figures (YYYY-MM-DD). Used as the sitemap lastmod of the size pages. */
export const SIZES_UPDATED = "2026-12-29";

export const CHECK_NOTE = "We check sizes and positions; the issuing authority decides acceptance.";

export interface Faq {
  q: string;
  a: string;
}

// ---------------------------------------------------------------- numbers
export const fmtMm = (n: number) => String(Number(n.toFixed(1)));

/** Inches as a fraction of eighths when that is exact ("1 3/8"), otherwise two decimals ("1.38"). */
export function fmtIn(mm: number): string {
  const eighths = (mm / 25.4) * 8;
  const rounded = Math.round(eighths);
  if (Math.abs(eighths - rounded) < 0.01) {
    const whole = Math.floor(rounded / 8);
    const rest = rounded % 8;
    if (rest === 0) return String(whole);
    let num = rest;
    let den = 8;
    while (num % 2 === 0) {
      num /= 2;
      den /= 2;
    }
    return whole ? `${whole} ${num}/${den}` : `${num}/${den}`;
  }
  return String(Number((mm / 25.4).toFixed(2)));
}

export const mmToPx = (mm: number, dpi = 300) => Math.round((mm * dpi) / 25.4);

const isWholeInch = (mm: number) => {
  const x = mm / 25.4;
  return Math.abs(x - Math.round(x)) < 0.001;
};

/** "35 × 45 mm", or "2 × 2 inch" for a size that is a whole number of inches. */
export const sizeName = (p: Preset) =>
  isWholeInch(p.widthMm) && isWholeInch(p.heightMm)
    ? `${fmtIn(p.widthMm)} × ${fmtIn(p.heightMm)} inch`
    : `${fmtMm(p.widthMm)} × ${fmtMm(p.heightMm)} mm`;

/** Short label for a dimension in a card or diagram: "2 in" or "35 mm". */
export const dimLabel = (mm: number) => (isWholeInch(mm) ? `${fmtIn(mm)} in` : `${fmtMm(mm)} mm`);

export const pixelSize = (p: Preset, dpi: number) => `${mmToPx(p.widthMm, dpi)} × ${mmToPx(p.heightMm, dpi)}`;

/** "32 to 36 mm", or undefined when the preset has no range. */
export function rangeMm(lo?: number, hi?: number): string | undefined {
  if (lo === undefined || hi === undefined) return undefined;
  return `${fmtMm(lo)} to ${fmtMm(hi)} mm`;
}
export function rangeIn(lo?: number, hi?: number): string | undefined {
  if (lo === undefined || hi === undefined) return undefined;
  return `${fmtIn(lo)} to ${fmtIn(hi)} in`;
}

/** Photos at actual size on one sheet of a paper (the studio's own layout). */
export const photosOnPaper = (p: Preset, paperId: string) => layoutSheet(p, paperId).placements.length;

// ------------------------------------------------------------------ paths
export const sizePath = (p: Preset) => `/${p.id}-photo/`;
/** The studio is English-only and opens on its default size; the size pages link to it. */
export const STUDIO_PATH = "/studio/";

// ------------------------------------------------------------------- meta
function trimTo(text: string, max: number): string {
  if (text.length <= max) return text;
  const cut = text.slice(0, max - 1);
  const at = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf(", "), cut.lastIndexOf(" "));
  return `${cut.slice(0, at > 60 ? at : max - 1).replace(/[,.;:]$/, "")}…`;
}
/** Fit a set of clauses into 120 to 160 characters. */
export function fitDescription(clauses: string[], fillers: string[]): string {
  let out = "";
  for (const c of clauses) {
    const next = out ? `${out} ${c}` : c;
    if (next.length <= 160) out = next;
    else if (!out) out = trimTo(c, 160);
  }
  for (const f of fillers) {
    if (out.length >= 120) break;
    if (`${out} ${f}`.length <= 160) out = `${out} ${f}`;
  }
  return out;
}

export const absolute = (path: string) => `${SITE_URL}${path}`;
