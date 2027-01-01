import type { ReactElement, ReactNode } from "react";
import { ArrowRight } from "lucide-react";
import { PAPERS, PRESETS } from "../../core/presets";
import type { Preset } from "../../core/types";
import { PresetDiagram } from "./Diagram";
import {
  CHECK_NOTE,
  STUDIO_PATH,
  type Faq,
  fitDescription,
  fmtIn,
  fmtMm,
  photosOnPaper,
  pixelSize,
  rangeIn,
  rangeMm,
  sizeName,
  sizePath,
} from "./content";
import { FaqList, PageShell, Section, SpecTable } from "./parts";

export interface PageDef {
  /** English path, for example /35x45-photo/. */
  path: string;
  title: string;
  description: string;
  crumb: string;
  faq: Faq[];
  element: ReactElement;
}

const MISTAKES = [
  "Stretching a photo to fit the size. Crop instead, so the face keeps its proportions.",
  "Treating the size as a pixel count only. A print is a physical size: print at actual size and measure one photo with a ruler.",
  "Printing with fit to page switched on. It scales the photo, so turn it off.",
  "Framing the head by eye. Use the head guides in the studio and check the measurement it shows.",
];

function sizePage(p: Preset): PageDef {
  const name = sizeName(p);
  const w = fmtMm(p.widthMm);
  const h = fmtMm(p.heightMm);
  const inches = `${fmtIn(p.widthMm)} × ${fmtIn(p.heightMm)} in`;
  const px300 = pixelSize(p, 300);
  const px600 = pixelSize(p, 600);
  const head = rangeMm(p.headMinMm, p.headMaxMm);
  const headIn = rangeIn(p.headMinMm, p.headMaxMm);
  const eye = rangeMm(p.eyeMinMm, p.eyeMaxMm);
  const eyeIn = rangeIn(p.eyeMinMm, p.eyeMaxMm);
  const sheet = (paperId: string) => photosOnPaper(p, paperId);
  const onSheet = PAPERS.map((paper) => ({ name: paper.name, n: sheet(paper.id) }));
  const title = `${name} photo: size, pixels and head position`;
  const headClause = head
    ? `Standard head range ${head}${eye ? `, eye line ${eye}` : ""}.`
    : undefined;

  const faq: Faq[] = [
    { q: `How big is a ${name} photo?`, a: `It is ${w} × ${h} mm, or ${inches}.` },
    {
      q: `How many pixels is a ${name} photo?`,
      a: `${px300} pixels at 300 DPI and ${px600} at 600 DPI. A print is set by its physical size, so the pixel count matters for uploads.`,
    },
    ...(head
      ? [
          {
            q: `How big should the head be in a ${name} photo?`,
            a: `Measured from the crown to the chin, the head should be ${head} (${headIn})${
              eye ? `, and the eye line ${eye} (${eyeIn}) up from the bottom edge` : ""
            }.`,
          },
        ]
      : []),
    {
      q: `How many ${name} photos fit on one sheet?`,
      a: `${sheet("4x6")} on a 4 × 6 in sheet, ${sheet("a4")} on A4 and ${sheet("letter")} on US Letter, all at actual size.`,
    },
    {
      q: "Should I crop or stretch the photo?",
      a: "Crop. Stretching changes the proportions of the face, so crop to the shape the size asks for.",
    },
  ];

  return {
    path: sizePath(p),
    title,
    description: fitDescription(
      [
        `${name} print: ${w} × ${h} mm, ${px300} px at 300 DPI.`,
        ...(headClause ? [headClause] : []),
        "Head and eye guides, photos per sheet and a free browser tool.",
      ],
      ["Nothing is uploaded."],
    ),
    crumb: `${name} photo`,
    faq,
    element: (
      <PageShell
        id={`${p.id}-photo`}
        eyebrow="Photo size"
        title={title}
        crumbs={[{ label: `${name} photo` }]}
        lede={`A ${name} print is ${w} × ${h} mm (${inches}). At 300 DPI that is ${px300} pixels. Print it at actual size, frame the head inside the range below, and check the measurements in the studio.`}
      >
        <Section title="The same size in every unit" id="units">
          <SpecTable
            caption={`${name} photo`}
            rows={[
              ["Millimetres", `${w} × ${h} mm`],
              ["Inches", inches],
              ["Pixels at 300 DPI", `${px300} px`],
              ["Pixels at 600 DPI", `${px600} px`],
            ]}
          />
        </Section>
        <Section title="Head and eye position" id="head">
          <PresetDiagram preset={p} />
          {(head || eye) && (
            <SpecTable
              caption="Standard head and eye ranges"
              rows={[
                ...(head ? [["Head, crown to chin", `${head} (${headIn})`] as [string, ReactNode]] : []),
                ...(eye ? [["Eye line, up from the bottom", `${eye} (${eyeIn})`] as [string, ReactNode]] : []),
              ]}
            />
          )}
          <p>
            These are PhotoMaster’s standard ranges for this print size. A document can set its own
            range, so check the issuing authority’s current instructions before you apply.
          </p>
        </Section>
        <Section title="Photos on one sheet" id="sheets">
          <SpecTable
            caption={`${name} photos at actual size, by paper`}
            rows={onSheet.map((r) => [r.name, String(r.n)])}
          />
          <p>
            Counts come from the studio’s print layout: edge to edge with guides on 4 × 6 in, and cut
            marks on the other papers. The paper turns to whichever direction holds more photos.
          </p>
        </Section>
        <Section title="Common mistakes" id="mistakes">
          <ul className="pg-rules">
            {MISTAKES.map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        </Section>
        <div className="pg-cta">
          <a className="primary" href={`${STUDIO_PATH}?doc=${encodeURIComponent(p.id)}`}>
            Open the studio for the {name} photo <ArrowRight size={15} className="pg-arrow" aria-hidden="true" />
          </a>
          <p className="pg-note">{CHECK_NOTE}</p>
        </div>
        <Section title="Where these figures come from" id="source">
          <p>
            They are PhotoMaster’s standard figures for a {name} print, not a copy of any one
            authority’s rule. Rules change, so check the current instructions of the office that
            receives your photo before you apply.
          </p>
        </Section>
        <Section title="Common questions" id="faq">
          <FaqList items={faq} />
        </Section>
      </PageShell>
    ),
  };
}

/** One English page per print size in PRESETS. */
export function sizePages(): PageDef[] {
  return PRESETS.map(sizePage);
}
