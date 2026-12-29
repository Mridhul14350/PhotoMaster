import {
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import {
  PAPERS,
  layoutSheet,
  sheetMm,
  MAX_SHEET_BORDER_MM,
  outputSize,
  type Crop,
  type Preset,
  type SheetMm,
  type SheetFill,
  type SheetLayout,
  type SheetOptions,
  type SheetOrientation,
  type SheetStyle,
} from "../../core/index";
import {
  MAX_CANVAS_AREA,
  downloadBlob,
  exportPhoto,
  renderPreview,
  type LoadedPhoto,
} from "../../browser/engine";
import { DOWNLOAD_NOTE } from "../../config";
import { kbLabel, trimNumber } from "../format";
import { PrintGuide } from "./PrintGuide";
import "./output.css";

export type OutputKind = "sheet" | "single" | "original";

export interface OutputPanelProps {
  preset: Preset;
  photo: LoadedPhoto;
  crop: Crop;
  /** Replacement background colour (engine `background` option). Ignored for original mode. */
  background?: string;
  checksSummary: { failing: number; unknown: number };
  /** Called after a successful download so the studio can show the tips ask. */
  onExported(kind: OutputKind): void;
  /** Paper, layout, file type and tab. Held by the studio so the sheet preview and saved projects share them. */
  state: OutputState;
  onState(patch: Partial<OutputState>): void;
  /** Optional: heading level for the panel title (default 2). */
  headingLevel?: 2 | 3;
}

export type SheetFormat = "jpeg" | "png" | "pdf";
export type SingleFormat = "jpeg" | "png" | "pdf";

/** Everything the person chose in the download panel. Lives in the studio, not in the panel. */
export interface OutputState {
  /** The tab picked so far; undefined until someone picks one. See `effectiveTab`. */
  tab?: OutputKind;
  paperId: string;
  style: SheetStyle;
  orientation: SheetOrientation;
  /** Photos on the sheet; undefined means as many as fit. */
  photos?: number;
  fill: SheetFill;
  /** White border around each photo in millimetres; 0 means no border. */
  borderMm: number;
  /** Dotted separator lines between photos. */
  separator: boolean;
  sheetFormat: SheetFormat;
  sheetDpi: number;
  singleFormat: SingleFormat;
  singleDpi: number;
}
export const DEFAULT_OUTPUT: OutputState = {
  paperId: "4x6",
  style: "edge-to-edge",
  orientation: "auto",
  fill: "centred",
  borderMm: 0,
  separator: false,
  sheetFormat: "jpeg",
  sheetDpi: 300,
  singleFormat: "jpeg",
  singleDpi: 300,
};

const TAB_LABEL: Record<OutputKind, string> = {
  sheet: "Print sheet",
  single: "Single photo",
  original: "Original",
};
const STYLE_LABEL: Record<SheetStyle, string> = {
  "edge-to-edge": "Edge-to-edge (photo lab)",
  "cut-marks": "With cut marks (home printer)",
};
const FILL_LABEL: Record<SheetFill, string> = {
  centred: "Centred, even border",
  corner: "From the top-left corner, blank paper in one area",
};
const FORMAT_LABEL = { jpeg: "JPG", png: "PNG", pdf: "PDF" } as const;
const MIME_LABEL: Record<string, string> = {
  "image/jpeg": "JPG",
  "image/png": "PNG",
  "image/heic": "HEIC",
  "image/heif": "HEIF",
  "image/webp": "WebP",
};

export function tabsFor(preset: Preset): OutputKind[] {
  return preset.mode === "original" ? ["original"] : ["sheet", "single"];
}

/** The tab the panel shows: the picked one when this size has it, else the first. */
export function effectiveTab(preset: Preset, picked: OutputKind | undefined): OutputKind {
  const tabs = tabsFor(preset);
  return picked && tabs.includes(picked) ? picked : tabs[0]!;
}
export const defaultStyle = (paperId: string): SheetStyle =>
  paperId === "4x6" ? "edge-to-edge" : "cut-marks";

function messageOf(e: unknown) {
  return e instanceof Error ? e.message : "The download failed. Try again.";
}
function codeOf(e: unknown) {
  return (e as { code?: unknown } | null)?.code;
}
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

const formatBytes = (bytes: number, unit: 1000 | 1024) => kbLabel(bytes / unit, unit);

function tryLayout(
  preset: Preset,
  paperId: string,
  dpi: number,
  options: SheetOptions,
): { layout?: SheetLayout; error?: string } {
  try {
    return { layout: layoutSheet(preset, paperId, dpi, options) };
  } catch (e) {
    return { error: messageOf(e) };
  }
}

interface Failure {
  lead?: string;
  message: string;
}
function explain(e: unknown): Failure {
  const message = messageOf(e);
  switch (codeOf(e)) {
    case "LOW_RESOLUTION":
      return { lead: "Not enough pixels.", message };
    case "FILE_SIZE_UNREACHABLE":
      return { lead: "The size limit can’t be reached.", message };
    case "SHEET_TOO_LARGE":
      return { lead: "Sheet too large for one image.", message };
    default:
      return { message };
  }
}

interface Done {
  kind: OutputKind;
  filename: string;
  /** Sheet only: what the guide should describe. */
  paperId?: string;
  style?: SheetStyle;
  count?: number;
}

interface PrintDocumentState {
  url: string;
  widthMm: number;
  heightMm: number;
  placements: SheetMm["placements"];
  marks: SheetMm["marks"];
  separators: SheetMm["separators"];
}

export function OutputPanel({
  preset,
  photo,
  crop,
  background,
  checksSummary,
  onExported,
  state,
  onState,
  headingLevel = 2,
}: OutputPanelProps) {
  const uid = useId();
  const tabs = tabsFor(preset);
  const tab: OutputKind =
    state.tab && tabs.includes(state.tab) ? state.tab : tabs[0]!;
  const { paperId, style, orientation, photos, fill, borderMm, separator, sheetFormat, sheetDpi, singleFormat, singleDpi } = state;
  const setPicked = (kind: OutputKind) => onState({ tab: kind });
  const setStyle = (v: SheetStyle) => onState({ style: v });
  const setOrientation = (v: SheetOrientation) => onState({ orientation: v });
  const setPhotos = (v: number | undefined) => onState({ photos: v });
  const setFill = (v: SheetFill) => onState({ fill: v });
  const setBorderMm = (v: number) => onState({ borderMm: v });
  const setSeparator = (v: boolean) => onState({ separator: v });
  const setSheetFormat = (v: SheetFormat) => onState({ sheetFormat: v });
  const setSheetDpi = (v: number) => onState({ sheetDpi: v });
  const setSingleFormat = (v: SingleFormat) => onState({ singleFormat: v });
  const setSingleDpi = (v: number) => onState({ singleDpi: v });

  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<Done | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [printDocument, setPrintDocument] = useState<PrintDocumentState | null>(null);
  const operation = useRef(0);
  const printUrl = useRef<string | null>(null);

  const releasePrintImage = () => {
    if (!printUrl.current) return;
    URL.revokeObjectURL(printUrl.current);
    printUrl.current = null;
  };

  useEffect(() => () => releasePrintImage(), []);
  useEffect(() => {
    if (!printDocument) return;
    let active = true;
    void (async () => {
      try {
        const images = [...document.querySelectorAll<HTMLImageElement>(".op-print-photo")];
        await Promise.all(images.map((image) => image.decode()));
        if (active) window.print();
      } catch (e) {
        if (active) {
          active = false;
          releasePrintImage();
          setPrintDocument(null);
          setFailure(explain(e));
        }
      }
    })();
    return () => { active = false; };
  }, [printDocument]);

  const isOriginal = preset.mode === "original";
  const activeBackground = isOriginal ? undefined : background;

  // Anything that changes the output makes a shown result stale. Primitive keys only: the studio may
  // hand over a new preset or crop object on every render.
  const signature = [
    photo.name,
    photo.width,
    photo.height,
    preset.id,
    crop.x,
    crop.y,
    crop.width,
    crop.height,
    activeBackground ?? "",
    tab,
    paperId,
    style,
    orientation,
    photos ?? "",
    fill,
    borderMm,
    separator,
    sheetFormat,
    sheetDpi,
    singleFormat,
    singleDpi,
  ].join("|");
  const firstSignature = useRef(signature);
  useEffect(() => {
    if (firstSignature.current === signature) return;
    firstSignature.current = signature;
    operation.current++;
    releasePrintImage();
    setPrintDocument(null);
    setDone(null);
    setFailure(null);
    setBusy(false);
  }, [signature]);

  const sheetOpts: SheetOptions = { style, orientation, borderMm, separator };
  const fit = tab === "sheet" ? tryLayout(preset, paperId, sheetDpi, sheetOpts) : {};
  const maxPhotos = fit.layout?.placements.length;
  const sheet = tab === "sheet" ? tryLayout(preset, paperId, sheetDpi, { ...sheetOpts, photos, fill }) : {};
  const sheetTooLarge =
    !!sheet.layout &&
    sheetFormat !== "pdf" &&
    sheet.layout.width * sheet.layout.height > MAX_CANVAS_AREA;
  const paper = PAPERS.find((p) => p.id === paperId) ?? PAPERS[0];

  const run = async (kind: OutputKind, action: "download" | "print" = "download") => {
    if (busy) return;
    if (action === "print") {
      releasePrintImage();
      setPrintDocument(null);
    }
    const mine = ++operation.current;
    setBusy(true);
    setDone(null);
    setFailure(null);
    try {
      const isSheet = kind === "sheet";
      const format =
        action === "print" ? "png" : isOriginal ? "jpeg" : isSheet ? sheetFormat : singleFormat;
      const out = await exportPhoto(photo, preset, crop, {
        format,
        dpi: isSheet ? sheetDpi : singleDpi,
        sheet: action === "print" ? false : isSheet,
        paperId: isSheet ? paperId : undefined,
        sheetStyle: isSheet ? style : undefined,
        sheetOrientation: isSheet ? orientation : undefined,
        sheetPhotos: isSheet ? photos : undefined,
        sheetFill: isSheet ? fill : undefined,
        sheetBorderMm: isSheet ? borderMm : undefined,
        sheetSeparator: isSheet ? separator : undefined,
        background: activeBackground,
      });
      if (mine !== operation.current) return;
      if (action === "print") {
        const layout = isSheet ? sheet.layout : undefined;
        if (isSheet && !layout)
          throw new Error("This print sheet no longer fits the selected paper.");
        const geometry = layout
          ? {
              widthMm: layout.widthMm,
              heightMm: layout.heightMm,
              ...sheetMm(layout, preset),
            }
          : {
              widthMm: preset.widthMm,
              heightMm: preset.heightMm,
              placements: [
                { x: 0, y: 0, width: preset.widthMm, height: preset.heightMm },
              ],
              marks: [],
              separators: [],
            };
        const url = URL.createObjectURL(out.blob);
        printUrl.current = url;
        setPrintDocument({ url, ...geometry });
      } else {
        downloadBlob(out.blob, out.filename);
      }
      if (action === "download") {
        setDone({
          kind,
          filename: out.filename,
          ...(isSheet
            ? {
                paperId,
                style,
                count: sheet.layout?.placements.length,
              }
            : {}),
        });
        onExported(kind);
      }
    } catch (e) {
      if (mine === operation.current) setFailure(explain(e));
    } finally {
      if (mine === operation.current) setBusy(false);
    }
  };

  const onTabKey = (event: KeyboardEvent<HTMLButtonElement>) => {
    const i = tabs.indexOf(tab);
    let next = -1;
    if (event.key === "ArrowRight") next = (i + 1) % tabs.length;
    else if (event.key === "ArrowLeft") next = (i - 1 + tabs.length) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    if (next < 0) return;
    event.preventDefault();
    setPicked(tabs[next]);
    document.getElementById(`${uid}-tab-${tabs[next]}`)?.focus();
  };

  const Heading = `h${headingLevel}` as "h2" | "h3";
  const backgroundWarning =
    !isOriginal && activeBackground && preset.backgroundEdit !== "allowed"
      ? preset.backgroundEdit === "forbidden"
        ? `Background edited. Not accepted for ${preset.name}.`
        : `Background edited. Check that the receiver accepts this for ${preset.name}.`
      : "";

  const disclaimer = (
    <p className="op-disclaimer">{DOWNLOAD_NOTE}</p>
  );
  const alert = backgroundWarning ? <p className="op-alert">{backgroundWarning}</p> : null;
  const gentleNote =
    !isOriginal && (checksSummary.failing > 0 || checksSummary.unknown > 0) ? (
      <p className="op-gentle">
        {checksSummary.failing > 0 &&
          `${plural(checksSummary.failing, "measurement")} ${checksSummary.failing === 1 ? "is" : "are"} outside the published range. You can still download.`}
        {checksSummary.failing > 0 && checksSummary.unknown > 0 && " "}
        {checksSummary.unknown > 0 &&
          `${plural(checksSummary.unknown, "check")} could not be measured.`}
      </p>
    ) : null;

  return (
    <section className="op" aria-label="Download">
      <Heading className="op-title">Print &amp; download</Heading>
      {tabs.length > 1 && (
        <div className="op-tabs" role="tablist" aria-label="Download type">
          {tabs.map((id) => (
            <button
              key={id}
              id={`${uid}-tab-${id}`}
              type="button"
              role="tab"
              className="op-tab"
              aria-selected={tab === id}
              aria-controls={`${uid}-panel`}
              tabIndex={tab === id ? 0 : -1}
              onClick={() => setPicked(id)}
              onKeyDown={onTabKey}
            >
              {TAB_LABEL[id]}
            </button>
          ))}
        </div>
      )}
      <div
        className={`op-panel op-panel--${tab}`}
        {...(tabs.length > 1
          ? {
              role: "tabpanel",
              id: `${uid}-panel`,
              "aria-labelledby": `${uid}-tab-${tab}`,
              tabIndex: 0,
            }
          : {})}
      >
        {tab === "sheet" && (
          <>
            <div className="op-summary">
              {sheet.layout && (
                <SheetThumb
                  photo={photo}
                  preset={preset}
                  crop={crop}
                  background={activeBackground}
                  paperId={paperId}
                  style={style}
                  orientation={orientation}
                  photos={photos}
                  fill={fill}
                  borderMm={borderMm}
                  separator={separator}
                  layout={sheet.layout}
                />
              )}
              <div>
                {sheet.layout ? (
                  <>
                    <p className="op-count">
                      {plural(sheet.layout.placements.length, "photo")} on one{" "}
                      {paper.name} sheet
                    </p>
                    <p className="op-sub">
                      {style === "edge-to-edge" ? "Edge-to-edge" : "Cut marks"},{" "}
                      {sheet.layout.orientation} · {sheet.layout.width} ×{" "}
                      {sheet.layout.height} px at {sheetDpi} DPI
                    </p>
                  </>
                ) : (
                  <p className="op-count">No photos fit</p>
                )}
                {sheet.error && <p className="op-sub">{sheet.error}</p>}
              </div>
            </div>
            <div className="op-field">
              <label htmlFor={`${uid}-paper`}>Paper size</label>
              <select
                id={`${uid}-paper`}
                className="op-select"
                value={paperId}
                disabled={busy}
                onChange={(event) => {
                  const id = event.target.value;
                  onState({
                    paperId: id,
                    style: defaultStyle(id),
                    sheetFormat: id === "4x6" ? "jpeg" : "pdf",
                  });
                }}
              >
                {PAPERS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="op-field">
              <label htmlFor={`${uid}-style`}>Layout</label>
              <select
                id={`${uid}-style`}
                className="op-select"
                value={style}
                disabled={busy}
                onChange={(event) => setStyle(event.target.value as SheetStyle)}
              >
                {(Object.keys(STYLE_LABEL) as SheetStyle[]).map((s) => (
                  <option key={s} value={s}>
                    {STYLE_LABEL[s]}
                  </option>
                ))}
              </select>
            </div>
            <div className="op-field">
              <label htmlFor={`${uid}-photos`}>Photos on sheet</label>
              <input
                id={`${uid}-photos`}
                className="op-select"
                type="number"
                inputMode="numeric"
                min={1}
                max={maxPhotos}
                step={1}
                value={photos ?? ""}
                placeholder={maxPhotos ? `Most that fit: ${maxPhotos}` : undefined}
                disabled={busy}
                onChange={(event) => {
                  const n = event.target.valueAsNumber;
                  setPhotos(Number.isNaN(n) ? undefined : n);
                }}
              />
              {photos !== undefined && maxPhotos !== undefined && photos > maxPhotos && (
                <p className="op-sub">Only {maxPhotos} fit on this paper, so the sheet uses {maxPhotos}.</p>
              )}
            </div>
            <div className="op-row">
              <Segmented<SheetFormat>
                label="File type"
                value={sheetFormat}
                options={["jpeg", "png", "pdf"] as const}
                render={(v) => FORMAT_LABEL[v]}
                disabled={busy}
                onChange={setSheetFormat}
              />
              <Segmented<number>
                label="Resolution"
                value={sheetDpi}
                options={[300, 600] as const}
                render={(v) => `${v} DPI`}
                disabled={busy}
                onChange={setSheetDpi}
              />
            </div>
            <details className="op-more">
              <summary>
                Paper orientation: {orientation === "auto" ? "automatic" : orientation}; placement:{" "}
                {fill}
              </summary>
              <div className="op-field">
                <label htmlFor={`${uid}-orient`}>Orientation</label>
                <select
                  id={`${uid}-orient`}
                  className="op-select"
                  value={orientation}
                  disabled={busy}
                  onChange={(event) =>
                    setOrientation(event.target.value as SheetOrientation)
                  }
                >
                  <option value="auto">Automatic (fits the most photos)</option>
                  <option value="portrait">Portrait</option>
                  <option value="landscape">Landscape</option>
                </select>
              </div>
              <div className="op-field">
                <label htmlFor={`${uid}-fill`}>Placement</label>
                <select
                  id={`${uid}-fill`}
                  className="op-select"
                  value={fill}
                  disabled={busy}
                  onChange={(event) => setFill(event.target.value as SheetFill)}
                >
                  {(Object.keys(FILL_LABEL) as SheetFill[]).map((f) => (
                    <option key={f} value={f}>
                      {FILL_LABEL[f]}
                    </option>
                  ))}
                </select>
              </div>
            </details>
            <details className="op-more">
              <summary>
                Border and cut lines: {borderMm > 0 ? `${borderMm} mm border` : "no border"}
                {separator ? ", separator on" : ""}
              </summary>
              <label className="op-check">
                <input
                  type="checkbox"
                  checked={borderMm > 0}
                  disabled={busy}
                  onChange={(event) => setBorderMm(event.target.checked ? 2 : 0)}
                />
                White border around each photo
              </label>
              {borderMm > 0 && (
                <div className="op-field">
                  <label htmlFor={`${uid}-border`}>Border width (mm)</label>
                  <input
                    id={`${uid}-border`}
                    className="op-select"
                    type="number"
                    inputMode="decimal"
                    min={0.5}
                    max={MAX_SHEET_BORDER_MM}
                    step={0.5}
                    value={borderMm}
                    disabled={busy}
                    onChange={(event) => {
                      const n = event.target.valueAsNumber;
                      if (Number.isFinite(n) && n > 0)
                        setBorderMm(Math.min(n, MAX_SHEET_BORDER_MM));
                    }}
                  />
                </div>
              )}
              <label className="op-check">
                <input
                  type="checkbox"
                  checked={separator}
                  disabled={busy}
                  onChange={(event) => setSeparator(event.target.checked)}
                />
                Dotted separator lines between photos, for cutting
              </label>
            </details>
            {sheetTooLarge && (
              <p className="op-alert" role="alert">
                <strong>Sheet too large for one image.</strong> At {sheetDpi} DPI
                this sheet is more than phones and tablets can render as a single raster image.
                Choose PDF, or use 300 DPI.
              </p>
            )}
            {gentleNote}
            <DownloadRow
              label="Download print sheet"
              busy={busy}
              disabled={!sheet.layout || sheetTooLarge}
              onClick={() => void run("sheet")}
              onPrint={() => void run("sheet", "print")}
              printDisabled={!sheet.layout}
              alert={alert}
              disclaimer={disclaimer}
            />
          </>
        )}

        {tab === "single" && (
          <>
            <div className="op-summary">
              <div>
                <p className="op-count">
                  {trimNumber(preset.widthMm)} × {trimNumber(preset.heightMm)} mm
                </p>
                <p className="op-sub">{singleSize(preset, singleDpi)}</p>
              </div>
            </div>
            <div className="op-row">
              <Segmented<SingleFormat>
                label="File type"
                value={singleFormat}
                options={["jpeg", "png", "pdf"] as const}
                render={(v) => FORMAT_LABEL[v]}
                disabled={busy}
                onChange={setSingleFormat}
              />
              <Segmented<number>
                label="Resolution"
                value={singleDpi}
                options={[300, 600] as const}
                render={(v) => `${v} DPI`}
                disabled={busy}
                onChange={setSingleDpi}
              />
            </div>
            {gentleNote}
            <DownloadRow
              label="Download photo"
              busy={busy}
              onClick={() => void run("single")}
              onPrint={() => void run("single", "print")}
              alert={alert}
              disclaimer={disclaimer}
            />
          </>
        )}

        {tab === "original" && (
          <>
            <div className="op-summary">
              <div>
                <p className="op-count">Your original file, unchanged</p>
                <p className="op-sub">
                  The application positions the photo itself.
                </p>
              </div>
            </div>
            <dl className="op-facts">
              <div>
                <dt>Your file</dt>
                <dd>
                  {MIME_LABEL[photo.mime] ?? photo.mime},{" "}
                  {formatBytes(photo.file.size, 1000)}
                  {photo.width > 0 && `, ${photo.width} × ${photo.height} px`}
                </dd>
              </div>
            </dl>
            <DownloadRow
              label="Download original"
              busy={busy}
              onClick={() => void run("original")}
              alert={alert}
              disclaimer={disclaimer}
            />
          </>
        )}

        {failure && (
          <p className="op-alert" role="alert">
            {failure.lead && <strong>{failure.lead} </strong>}
            {failure.message}
          </p>
        )}
        <div className="op-status" role="status" aria-live="polite">
          {busy && <p>Preparing your download…</p>}
          {done && !busy && (
            <>
              {done.kind === "original" ? (
                <p className="op-result">
                  <strong>Original file downloaded without edits.</strong>
                  <span>{done.filename}</span>
                </p>
              ) : (
                <p className="op-result">
                  <strong>Downloaded {done.filename}</strong>
                  {(done.kind === "sheet" || done.kind === "single") && (
                    <span>Print at actual size, with scaling turned off.</span>
                  )}
                </p>
              )}
            </>
          )}
        </div>
        {done?.kind === "sheet" && !busy && (
          <PrintGuide
            preset={preset}
            paperId={done.paperId}
            style={done.style}
            count={done.count}
          />
        )}
        {printDocument &&
          createPortal(<PrintDocument document={printDocument} />, document.body)}
      </div>
    </section>
  );
}

function singleSize(preset: Preset, dpi: number) {
  try {
    const s = outputSize(preset, dpi);
    return `${s.width} × ${s.height} px at ${dpi} DPI`;
  } catch {
    return `${dpi} DPI`;
  }
}

function DownloadRow({
  label,
  busy,
  disabled,
  onClick,
  onPrint,
  printDisabled,
  alert,
  disclaimer,
}: {
  label: string;
  busy: boolean;
  disabled?: boolean;
  onClick(): void;
  onPrint?(): void;
  printDisabled?: boolean;
  /** A warning that belongs right above the button, where the decision to download is made. */
  alert?: ReactNode;
  disclaimer: ReactNode;
}) {
  return (
    <div className="op-action">
      {alert}
      <div className={`op-buttons${onPrint ? " has-print" : ""}`}>
        <button
          type="button"
          className="op-primary"
          disabled={busy || disabled}
          onClick={onClick}
        >
          {busy ? "Preparing…" : label}
        </button>
        {onPrint && (
          <button
            type="button"
            className="op-secondary"
            disabled={busy || printDisabled}
            onClick={onPrint}
          >
            Print
          </button>
        )}
      </div>
      {disclaimer}
    </div>
  );
}

function PrintDocument({ document: print }: { document: PrintDocumentState }) {
  return (
    <div className="op-print-document">
      <style>{`@page { size: ${print.widthMm}mm ${print.heightMm}mm; margin: 0; }`}</style>
      <div
        className="op-print-page"
        style={{ width: `${print.widthMm}mm`, height: `${print.heightMm}mm` }}
      >
        {print.placements.map((placement, index) => (
          <img
            key={index}
            className="op-print-photo"
            src={print.url}
            alt=""
            style={{
              left: `${placement.x}mm`,
              top: `${placement.y}mm`,
              width: `${placement.width}mm`,
              height: `${placement.height}mm`,
            }}
          />
        ))}
        <svg
          className="op-print-guides"
          viewBox={`0 0 ${print.widthMm} ${print.heightMm}`}
          aria-hidden="true"
          focusable="false"
        >
          {print.marks.map((mark, index) => (
            <line
              key={`mark-${index}`}
              x1={mark.x1}
              y1={mark.y1}
              x2={mark.x2}
              y2={mark.y2}
              stroke="#666"
              strokeWidth="0.2"
            />
          ))}
          {print.separators.map((line, index) => (
            <line
              key={`separator-${index}`}
              x1={line.x1}
              y1={line.y1}
              x2={line.x2}
              y2={line.y2}
              stroke="#888"
              strokeWidth="0.2"
              strokeDasharray="1 1"
            />
          ))}
        </svg>
      </div>
    </div>
  );
}

function Segmented<T extends string | number>({
  label,
  value,
  options,
  render,
  disabled,
  onChange,
}: {
  label: string;
  value: T;
  options: readonly T[];
  render(v: T): string;
  disabled?: boolean;
  onChange(v: T): void;
}) {
  return (
    <div className="op-field op-seg-field">
      <span className="op-label">{label}</span>
      <div className="op-seg" role="group" aria-label={label}>
        {options.map((o) => (
          <button
            key={String(o)}
            type="button"
            disabled={disabled}
            aria-pressed={value === o}
            onClick={() => onChange(o)}
          >
            {render(o)}
          </button>
        ))}
      </div>
    </div>
  );
}

/** The real sheet, small: the engine's own renderer, re-drawn once per frame at most. */
function SheetThumb({
  photo,
  preset,
  crop,
  background,
  paperId,
  style,
  orientation,
  photos,
  fill,
  borderMm,
  separator,
  layout,
}: {
  photo: LoadedPhoto;
  preset: Preset;
  crop: Crop;
  background?: string;
  paperId: string;
  style: SheetStyle;
  orientation: SheetOrientation;
  photos?: number;
  fill: SheetFill;
  borderMm: number;
  separator: boolean;
  layout: SheetLayout;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const cropKey = `${crop.x}|${crop.y}|${crop.width}|${crop.height}`;
  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const frame = requestAnimationFrame(() => {
      try {
        renderPreview(canvas, photo, preset, crop, {
          sheet: true,
          paperId,
          dpi: 300,
          sheetStyle: style,
          sheetOrientation: orientation,
          sheetPhotos: photos,
          sheetFill: fill,
          sheetBorderMm: borderMm,
          sheetSeparator: separator,
          background,
        });
      } catch {
        /* the count and size text still describe the sheet */
      }
    });
    return () => cancelAnimationFrame(frame);
    // crop and preset are keyed by their values (see cropKey and preset.id); object identity may change every render.
  }, [photo, preset.id, cropKey, background, paperId, style, orientation, photos, fill, borderMm, separator]);
  return (
    <div
      className="op-thumb"
      data-orientation={layout.orientation}
      aria-hidden="true"
    >
      <canvas ref={ref} />
    </div>
  );
}
