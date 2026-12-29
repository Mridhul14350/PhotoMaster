import { useId, useState, useSyncExternalStore, type KeyboardEvent } from "react";
import { Check, ChevronDown, Minus, TriangleAlert, X } from "lucide-react";
import type { MeasurementCheck, Preset } from "../../core/index";
import type { PhotoCheck } from "../../core/analysis";
import {
  CHECK_HINTS,
  CHECK_LABELS,
  PHOTO_CHECK_LABELS,
  PHOTO_CHECK_ORDER,
  checkRange,
  checkValue,
  photoStatusWord,
  statusWord,
  type FileCheck,
} from "../checks";

export interface Summary {
  tone: "fit" | "look" | "pending";
  title: string;
  detail: string;
  /** Things to look at: failed measurements and photo checks that warn. */
  failing: number;
  /** Checks that could not be judged (no head positions yet, no range for this size). */
  unknown: number;
}

/** One verdict for the panel and the output tabs. Facts only, never "approved". */
export function summarize(
  original: boolean,
  measure: MeasurementCheck[],
  photoChecks: PhotoCheck[],
  file: FileCheck[],
): Summary {
  const rows = original ? file : measure;
  const failing =
    rows.filter((r) => r.status === "fail").length +
    photoChecks.filter((c) => c.status === "warn").length;
  const unknown =
    rows.filter((r) => r.status === "unknown").length +
    photoChecks.filter((c) => c.status === "unknown").length;
  const head = measure.find((m) => m.id === "head");
  const pending = !original && head?.status === "unknown" && head.valueMm === undefined;
  if (pending)
    return {
      tone: "pending",
      title: "Not measured yet",
      detail:
        "Auto-frame the photo, or set the head positions under Adjust precisely, and the lines and numbers appear here.",
      failing,
      unknown,
    };
  if (failing)
    return {
      tone: "look",
      title: failing === 1 ? "1 thing to look at" : `${failing} things to look at`,
      detail: "Each item is marked below with what was measured and what is allowed.",
      failing,
      unknown,
    };
  return {
    tone: "fit",
    title: original ? "File fits" : "Measurements fit",
    detail: original
      ? "The file type, size and pixels are inside the published limits. The issuing authority decides acceptance."
      : "Head, eye line, centring and resolution are inside the published ranges. The issuing authority decides acceptance.",
    failing,
    unknown,
  };
}

/** What only a person can judge: expression, glasses and how recent the photo is. */
export const YOU_CHECK: string[] = [
  "Expression: check what the rules say about smiling and open eyes.",
  "Glasses: check what the rules say about glasses and head coverings.",
  "Recency: use a recent photo, and check how recent the rules require.",
];
function StatusIcon({ status }: { status: string }) {
  const props = { size: 15, "aria-hidden": true, strokeWidth: 2.2 } as const;
  if (status === "pass") return <Check {...props} />;
  if (status === "fail") return <X {...props} />;
  if (status === "warn") return <TriangleAlert {...props} />;
  return <Minus {...props} />;
}

/** The stacked phone layout. Below this width the measurement list folds away. */
export const NARROW_QUERY = "(max-width: 760px)";
function subscribeNarrow(notify: () => void) {
  const query = window.matchMedia(NARROW_QUERY);
  query.addEventListener("change", notify);
  return () => query.removeEventListener("change", notify);
}
export function useNarrow(): boolean {
  return useSyncExternalStore(
    subscribeNarrow,
    () => window.matchMedia(NARROW_QUERY).matches,
    () => false,
  );
}

/** The one-line result. On its own so the download can sit right under it on a phone. */
export function Verdict({ summary }: { summary: Summary }) {
  return (
    <div className={`verdict ${summary.tone}`}>
      <b className="serif">{summary.title}</b>
      <p>{summary.detail}</p>
    </div>
  );
}

/** Every measured value with its allowed range. A folded section on a phone, open only when something needs a look. */
export function CheckDetails({
  preset,
  measure,
  photoChecks,
  file,
  summary,
  section,
}: {
  preset: Preset;
  measure: MeasurementCheck[];
  photoChecks: PhotoCheck[];
  file: FileCheck[];
  summary: Summary;
  section?: "measurements" | "photo" | "file";
}) {
  const narrow = useNarrow();
  // Someone's own choice wins; until then it is open only when something needs a look.
  const [chosen, setChosen] = useState<boolean | null>(null);
  const [showAll, setShowAll] = useState(false);
  const original = preset.mode === "original";
  const ordered = PHOTO_CHECK_ORDER.map((id) => photoChecks.find((c) => c.id === id)).filter(
    (c): c is PhotoCheck => !!c,
  );
  const body = (
    <>
      {!original && (!section || section === "measurements") && measure.length > 0 && (
        <div className="check-group" role="region" aria-label="Measurements">
          <h3>Measurements</h3>
          <ul className="check-list">
            {measure.map((check) => {
              const value = checkValue(check);
              const allowed = checkRange(check);
              return (
                <li key={check.id} className={`check ${check.status}`} data-check={check.id}>
                  <StatusIcon status={check.status} />
                  <div>
                    <div className="check-line">
                      <span className="check-label">{CHECK_LABELS[check.id]}</span>
                      <span className="check-word">{statusWord(check)}</span>
                    </div>
                    <div className="check-hint">{CHECK_HINTS[check.id]}</div>
                    {(value || allowed) && (
                      <div className="check-values">
                        {value}
                        {value && allowed ? " · " : ""}
                        {allowed && `allowed ${allowed}`}
                      </div>
                    )}
                    {check.status !== "pass" && (
                      <div className="check-message">{check.message}</div>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {original && (!section || section === "file") && file.length > 0 && (
        <div className="check-group" role="region" aria-label="File checks">
          <h3>File</h3>
          <ul className="check-list">
            {file.map((check) => (
              <li key={check.id} className={`check ${check.status}`} data-check={check.id}>
                <StatusIcon status={check.status} />
                <div>
                  <div className="check-line">
                    <span className="check-label">{check.label}</span>
                    <span className="check-word">
                      {check.status === "pass" ? "Fits" : check.status === "fail" ? "Outside limit" : "Not checked"}
                    </span>
                  </div>
                  <div className="check-values">
                    {check.value}
                    {check.value && check.range ? " · " : ""}
                    {check.range && `allowed ${check.range}`}
                  </div>
                  {check.status !== "pass" && <div className="check-message">{check.message}</div>}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
      {!original && (!section || section === "photo") && (
        <div className="check-group" role="region" aria-label="Photo checks">
          <h3>Photo checks</h3>
          {ordered.length ? (
            <ul className="check-list">
              {ordered.map((check) => (
                <li key={check.id} className={`check ${check.status}`} data-check={check.id}>
                  <StatusIcon status={check.status} />
                  <div>
                    <div className="check-line">
                      <span className="check-label">{PHOTO_CHECK_LABELS[check.id]}</span>
                      <span className="check-word">{photoStatusWord(check)}</span>
                    </div>
                    <div className="check-message">{check.message}</div>
                    {check.status === "warn" && check.tip && (
                      <div className="check-tip">{check.tip}</div>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="fine-print">Reading the photo…</p>
          )}
          <p className="fine-print">
            These read the pixels and can be wrong. Look at the photo yourself too.
          </p>
        </div>
      )}
      {!original && section === "measurements" && (
        <button
          className="check-more"
          type="button"
          aria-expanded={showAll}
          onClick={() => setShowAll((value) => !value)}
        >
          {showAll ? "Show fewer details" : "Show all measurements and checks"}
          <ChevronDown size={15} aria-hidden="true" />
        </button>
      )}
    </>
  );
  const detailsClass = `check-details${showAll ? " show-all" : ""}`;
  if (!narrow) return <section className={detailsClass} aria-label="Checks">{body}</section>;
  const open = chosen ?? (section ? true : summary.failing > 0);
  const label =
    section === "measurements" ? "Measurements" :
    section === "photo" ? "Photo checks" :
    section === "file" || original ? "File checks" :
    "Measurements and photo checks";
  return (
    <details
      className={`${detailsClass} check-fold`}
      data-expanded={showAll}
      open={open}
      onToggle={(event) => setChosen(event.currentTarget.open)}
    >
      <summary>
        <span>{label}</span>
        {summary.failing > 0 && (
          <em>{summary.failing === 1 ? "1 to look at" : `${summary.failing} to look at`}</em>
        )}
        <ChevronDown size={16} aria-hidden="true" />
      </summary>
      {body}
    </details>
  );
}

/** What only a person can judge: the rules for the size and the office that receives the photo. */
export function YouCheck({
  preset,
  hasPhoto,
}: {
  preset: Preset;
  hasPhoto: boolean;
}) {
  return (
    <section className="check-group you-check" aria-label={hasPhoto ? "You check" : "Before you take the photo"}>
      <h3>{hasPhoto ? "You check" : "Before you take the photo"}</h3>
      <ul>
        {YOU_CHECK.map((rule) => (
          <li key={rule}>{rule}</li>
        ))}
      </ul>
      <p className="fine-print">
        {hasPhoto
          ? `A tool cannot judge these. Check them against the rules of the office that receives the ${preset.name} photo.`
          : `These come from the rules of the office that receives the ${preset.name} photo.`}
      </p>
    </section>
  );
}

type ReviewTab = "measurements" | "photo" | "you" | "file";

/** The selected review view, with all check data kept available without crowding the download panel. */
export function ReviewTabs({
  preset,
  measure,
  photoChecks,
  file,
  summary,
}: {
  preset: Preset;
  measure: MeasurementCheck[];
  photoChecks: PhotoCheck[];
  file: FileCheck[];
  summary: Summary;
}) {
  const uid = useId();
  const original = preset.mode === "original";
  const tabs: { id: ReviewTab; label: string }[] = original
    ? [
        { id: "file", label: "File checks" },
        { id: "you", label: "Your check" },
      ]
    : [
        { id: "measurements", label: "Measurements" },
        { id: "photo", label: "Photo checks" },
        { id: "you", label: "Your check" },
      ];
  const [picked, setPicked] = useState<ReviewTab>(tabs[0]!.id);
  const selected = tabs.some((tab) => tab.id === picked) ? picked : tabs[0]!.id;
  const active = tabs.findIndex((tab) => tab.id === selected);
  const choose = (index: number) => {
    const tab = tabs[index]!;
    setPicked(tab.id);
    document.getElementById(`${uid}-tab-${tab.id}`)?.focus();
  };
  const keyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key === "ArrowRight") {
      event.preventDefault();
      choose((active + 1) % tabs.length);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      choose((active - 1 + tabs.length) % tabs.length);
    } else if (event.key === "Home") {
      event.preventDefault();
      choose(0);
    } else if (event.key === "End") {
      event.preventDefault();
      choose(tabs.length - 1);
    }
  };

  return (
    <section className="review" aria-label="Photo review">
      <div className="review-tabs" role="tablist" aria-label="Photo review">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            id={`${uid}-tab-${tab.id}`}
            type="button"
            role="tab"
            aria-selected={selected === tab.id}
            aria-controls={`${uid}-panel`}
            tabIndex={selected === tab.id ? 0 : -1}
            onClick={() => setPicked(tab.id)}
            onKeyDown={keyDown}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <div
        className="review-panel"
        id={`${uid}-panel`}
        role="tabpanel"
        aria-labelledby={`${uid}-tab-${selected}`}
        data-review-section={selected}
        tabIndex={0}
      >
        {selected === "you" ? (
          <YouCheck preset={preset} hasPhoto />
        ) : (
          <CheckDetails
            preset={preset}
            measure={selected === "measurements" ? measure : []}
            photoChecks={selected === "photo" ? photoChecks : []}
            file={selected === "file" ? file : []}
            summary={summary}
            section={selected === "measurements" || selected === "photo" || selected === "file" ? selected : undefined}
          />
        )}
      </div>
    </section>
  );
}
