import type { Preset, SheetStyle } from "../../core/index";

export interface PrintGuideProps {
  preset: Preset;
  /** Paper the sheet was made for ("4x6", "5x7", "a4", "letter"). Default "4x6". */
  paperId?: string;
  /** Sheet style that was exported. Default: edge-to-edge on 4x6, cut marks otherwise. */
  style?: SheetStyle;
  /** Photos on the sheet, for the cutting step. */
  count?: number;
}

/** Printing steps shown after a sheet export. Plain steps, no icons. */
export function PrintGuide({
  preset,
  paperId = "4x6",
  style,
  count,
}: PrintGuideProps) {
  const lab = paperId === "4x6";
  const marks = (style ?? (lab ? "edge-to-edge" : "cut-marks")) === "cut-marks";
  const size = `${round(preset.widthMm)} × ${round(preset.heightMm)} mm`;

  return (
    <section className="op-guide" aria-labelledby="op-guide-title">
      <h3 id="op-guide-title">
        {lab ? "Print the 4 × 6 sheet" : "Print at home, at actual size"}
      </h3>
      {lab ? (
        <ol>
          <li>
            Order a 4 × 6 in print at any photo lab or kiosk. Upload the file
            you just downloaded, or use the in-store kiosk.
          </li>
          <li>
            Choose “no borders” or “don’t crop” if it is offered, and print at
            actual size.
          </li>
          <li>
            Cut along the guides
            {count ? `: ${count} photos, each ${size}` : `. Each photo is ${size}`}
            .
          </li>
        </ol>
      ) : (
        <ol>
          <li>
            Open the file and print at 100% or “actual size”. Turn off “fit to
            page”.
          </li>
          <li>Use photo paper if you have it. Plain paper prints look flat.</li>
          <li>
            Cut {marks ? "along the corner marks" : "along the guides"}
            {count ? `: ${count} photos, each ${size}` : `. Each photo is ${size}`}
            .
          </li>
        </ol>
      )}
      {!lab && (
        <p className="op-guide-note">
          A lab print is usually sharper. Choose the 4 × 6 in sheet for a photo
          lab.
        </p>
      )}
    </section>
  );
}

const round = (n: number) => Math.round(n * 10) / 10;
