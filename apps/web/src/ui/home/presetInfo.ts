import type { Preset } from "../../core/index";
import { trimNumber } from "../format";

const mm = (n: number) => trimNumber(n, 3);

/** Head height, crown to chin, as the preset states it: "32–36 mm". */
export function headRange(p: Preset): string | undefined {
  return p.headMinMm !== undefined && p.headMaxMm !== undefined
    ? `${mm(p.headMinMm)}–${mm(p.headMaxMm)} mm`
    : undefined;
}

/** Eye line from the bottom edge, where the preset states one (2 × 2 in only). */
export function eyeRange(p: Preset): string | undefined {
  return p.eyeMinMm !== undefined && p.eyeMaxMm !== undefined
    ? `${mm(p.eyeMinMm)}–${mm(p.eyeMaxMm)} mm`
    : undefined;
}

/** Where the static size page for a preset lives. */
export const presetPagePath = (p: Pick<Preset, "id">) => `/${p.id}-photo/`;
