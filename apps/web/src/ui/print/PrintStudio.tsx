import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, Printer, RefreshCw, Upload } from "lucide-react";
import { SITE_URL } from "../../config.js";
import { createPrintApi, PrintApiError, type PrintApi } from "./api.js";
import {
  consumePrintAgentHandoff,
  exchangePrintAgentHandoff,
  printAgentLaunchUrl,
} from "./agent.js";
import type {
  ImageMetadata,
  PreviewResult,
  PrintJob,
  PrintLogEntry,
  PrintPreset,
  PrintSettings,
  PrinterCapabilities,
  PrinterSummary,
  Profile,
} from "./types.js";
import "./print.css";

type ConnectionState = "disconnected" | "connecting" | "connected" | "error";

const launchReturnUrl = new URL("/print-studio/", SITE_URL).href;
const settingsKey = (settings: PrintSettings) => JSON.stringify(settings);

function messageOf(error: unknown): string {
  if (error instanceof PrintApiError) return error.message;
  return error instanceof Error ? error.message : "The local Print Agent could not be reached.";
}

export function PrintStudio() {
  const [connection, setConnection] = useState<ConnectionState>("disconnected");
  const [connectionMessage, setConnectionMessage] = useState(
    "Print Agent not connected. Printing requires the PhotoMaster Print Agent on this Windows computer. Your photo stays on this device.",
  );
  const [api, setApi] = useState<PrintApi | null>(null);
  const [printers, setPrinters] = useState<PrinterSummary[]>([]);
  const [capabilities, setCapabilities] = useState<PrinterCapabilities | null>(null);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [presets, setPresets] = useState<PrintPreset[]>([]);
  const [recentJobs, setRecentJobs] = useState<PrintLogEntry[]>([]);
  const [settings, setSettings] = useState<PrintSettings | null>(null);
  const [image, setImage] = useState<ImageMetadata | null>(null);
  const [preview, setPreview] = useState<PreviewResult | null>(null);
  const [previewSettingsKey, setPreviewSettingsKey] = useState("");
  const [previewPending, setPreviewPending] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const [softProof, setSoftProof] = useState(true);
  const [job, setJob] = useState<PrintJob | null>(null);
  const [actionError, setActionError] = useState("");
  const attemptId = useRef(0);
  const launchTimer = useRef<number | null>(null);

  const clearLaunchTimer = useCallback(() => {
    if (launchTimer.current !== null) {
      window.clearTimeout(launchTimer.current);
      launchTimer.current = null;
    }
  }, []);

  const connectWithHandoff = useCallback(async (handoff: { port: number; ticket: string }) => {
    const attempt = ++attemptId.current;
    clearLaunchTimer();
    setConnection("connecting");
    setConnectionMessage("Connecting to the local Print Agent…");
    setActionError("");
    try {
      const session = await exchangePrintAgentHandoff(handoff);
      if (attempt !== attemptId.current) return;
      const client = createPrintApi(session);
      setApi(client);

      const [availablePrinters, availableProfiles, availablePresets, logs] = await Promise.all([
        client.listPrinters(),
        client.listProfiles(),
        client.listPresets(),
        client.listPrintLogs(),
      ]);
      if (attempt !== attemptId.current) return;

      setPrinters(availablePrinters);
      setProfiles(availableProfiles);
      setPresets(availablePresets);
      setRecentJobs(logs);
      const selectedPrinter =
        availablePrinters.find((printer) => printer.isDefault) ?? availablePrinters[0];
      if (selectedPrinter) {
        const [availableCapabilities, printerSettings] = await Promise.all([
          client.getPrinterCapabilities(selectedPrinter.name),
          client.getPrinterSettings(selectedPrinter.name),
        ]);
        if (attempt !== attemptId.current) return;
        setCapabilities(availableCapabilities);
        setSettings(printerSettings);
      } else {
        setCapabilities(null);
        setSettings(null);
      }
      setConnection("connected");
      setConnectionMessage(
        selectedPrinter
          ? "Connected to the local Print Agent"
          : "Connected to the local Print Agent. No printer is currently available.",
      );
    } catch (error) {
      if (attempt !== attemptId.current) return;
      setApi(null);
      setConnection("error");
      setConnectionMessage(`Could not connect to the local Print Agent. ${messageOf(error)} Try again when the agent is available.`);
    }
  }, [clearLaunchTimer]);

  useEffect(() => {
    const onHash = () => {
      const hash = window.location.hash;
      if (!hash) return;
      const cleanUrl = `${window.location.pathname}${window.location.search}`;
      const handoff = consumePrintAgentHandoff(hash, cleanUrl, (url) => {
        window.history.replaceState(window.history.state, "", url);
      });
      if (!handoff) {
        ++attemptId.current;
        clearLaunchTimer();
        setConnection("disconnected");
        setConnectionMessage("The Print Agent handoff is invalid or expired. Open the agent again to start a fresh connection.");
        return;
      }
      void connectWithHandoff(handoff);
    };

    onHash();
    window.addEventListener("hashchange", onHash);
    return () => {
      window.removeEventListener("hashchange", onHash);
      ++attemptId.current;
      clearLaunchTimer();
    };
  }, [clearLaunchTimer, connectWithHandoff]);

  useEffect(() => {
    if (!api || !image || !settings) return;
    let active = true;
    const signature = settingsKey(settings);
    setPreviewPending(true);
    setPreviewError("");
    void api.renderPreview(image.id, settings)
      .then((result) => {
        if (!active) return;
        setPreview(result);
        setPreviewSettingsKey(signature);
      })
      .catch((error: unknown) => {
        if (!active) return;
        setPreviewError(`Preview could not be updated. ${messageOf(error)}`);
      })
      .finally(() => {
        if (active) setPreviewPending(false);
      });
    return () => {
      active = false;
    };
  }, [api, image, settings]);

  useEffect(() => {
    if (!api || !job || (job.status !== "queued" && job.status !== "printing")) return;
    let active = true;
    const poll = async () => {
      try {
        const latest = await api.getPrintJob(job.id);
        if (active) setJob(latest);
      } catch (error) {
        if (active) setActionError(`Could not refresh print status. ${messageOf(error)}`);
      }
    };
    const timer = window.setInterval(() => void poll(), 1000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [api, job]);

  const startConnection = () => {
    const attempt = ++attemptId.current;
    setConnection("connecting");
    setConnectionMessage("Waiting for the Print Agent to open this page…");
    setApi(null);
    clearLaunchTimer();
    launchTimer.current = window.setTimeout(() => {
      if (attempt !== attemptId.current) return;
      setConnection("disconnected");
      setConnectionMessage(
        "Still waiting for the Print Agent. Check that it is installed, then try again; a later handoff can still connect.",
      );
      launchTimer.current = null;
    }, 30_000);

    const launcher = document.createElement("a");
    launcher.href = printAgentLaunchUrl(launchReturnUrl);
    launcher.rel = "noreferrer";
    launcher.hidden = true;
    document.body.append(launcher);
    launcher.click();
    launcher.remove();
  };

  const choosePhoto = async () => {
    if (!api) return;
    setActionError("");
    try {
      const selected = await api.openImage();
      if (!selected) return;
      setImage(selected);
      setPreview(null);
      setPreviewSettingsKey("");
    } catch (error) {
      setActionError(`Could not open a photo from the Print Agent. ${messageOf(error)}`);
    }
  };

  const changePrinter = async (printerName: string) => {
    if (!api) return;
    setActionError("");
    setPreview(null);
    setPreviewSettingsKey("");
    setSettings(null);
    try {
      const [nextCapabilities, nextSettings] = await Promise.all([
        api.getPrinterCapabilities(printerName),
        api.getPrinterSettings(printerName),
      ]);
      setCapabilities(nextCapabilities);
      setSettings(nextSettings);
    } catch (error) {
      setActionError(`Could not load settings for ${printerName}. ${messageOf(error)}`);
    }
  };

  const updateSettings = (change: Partial<PrintSettings>) => {
    setSettings((current) => current ? { ...current, ...change } : current);
  };

  const currentPreview =
    !!preview && !!settings && !previewPending && previewSettingsKey === settingsKey(settings);
  const canPrint =
    connection === "connected" &&
    !!api &&
    !!image &&
    !!settings &&
    !!settings.printerName &&
    !!settings.paperSizeId &&
    settings.widthMm > 0 &&
    settings.heightMm > 0 &&
    !!settings.mediaTypeId &&
    !!settings.qualityId &&
    !!settings.colorOwner &&
    currentPreview;

  const printPhoto = async () => {
    if (!api || !image || !settings || !canPrint) return;
    setActionError("");
    try {
      const created = await api.createPrintJob(image.id, settings);
      setJob(created);
      if (created.status === "completed" || created.status === "failed" || created.status === "cancelled") {
        setRecentJobs(await api.listPrintLogs());
      }
    } catch (error) {
      setActionError(`Print job could not be started. ${messageOf(error)}`);
    }
  };

  const cancelJob = async () => {
    if (!api || !job?.canCancel) return;
    try {
      setJob(await api.cancelPrintJob(job.id));
    } catch (error) {
      setActionError(`Print job could not be cancelled. ${messageOf(error)}`);
    }
  };

  const disconnected = connection !== "connected";
  const statusClass = connection === "connected" ? "print-status-connected" : "print-status-disconnected";
  const statusLabel =
    connection === "connected"
      ? "Connected"
      : connection === "connecting"
        ? "Connecting"
        : connection === "error"
          ? "Connection needs attention"
          : "Disconnected";

  return (
    <main id="main" className="print-studio-page" data-pp-page="print-studio">
      <header className="print-studio-heading">
        <p className="eyebrow">Local photo printing</p>
        <h1 className="serif">Print Studio</h1>
        <p className="print-studio-lede">Prepare a photo for your home printer.</p>
      </header>

      <section className={`print-connection-card ${statusClass}`} aria-labelledby="print-connection-title">
        <div className="print-connection-copy">
          <div className="print-connection-title-row">
            {connection === "connected" ? <Check aria-hidden size={19} /> : <AlertTriangle aria-hidden size={19} />}
            <h2 id="print-connection-title">Local Print Agent: {statusLabel.toLowerCase()}</h2>
          </div>
          <p role="status" aria-live="polite">{connectionMessage}</p>
          {connection !== "connected" && (
            <p className="print-muted-copy">
              This page only works with a compatible Windows Print Agent running on this computer. Photos stay here; they are not sent to PhotoMaster.
            </p>
          )}
        </div>
        {connection !== "connected" && (
          <button
            type="button"
            className="primary print-connection-action"
            onClick={startConnection}
            disabled={connection === "connecting"}
          >
            <Printer size={16} aria-hidden />
            Open Print Agent
          </button>
        )}
      </section>

      {actionError && <p className="print-error" role="alert">{actionError}</p>}

      <div className="print-workspace">
        <section className="print-preview-panel" aria-labelledby="print-preview-heading">
          <div className="print-panel-heading">
            <div>
              <p className="eyebrow">Review</p>
              <h2 id="print-preview-heading">Paper and photo preview</h2>
            </div>
            <button
              type="button"
              className="secondary small-button"
              onClick={() => void choosePhoto()}
              disabled={disconnected}
            >
              <Upload size={15} aria-hidden />
              Choose photo
            </button>
          </div>
          <div className={`print-paper-stage${softProof ? " is-soft-proof" : ""}`}>
            <div className="print-paper">
              {preview?.previewDataUrl && image ? (
                <img src={preview.previewDataUrl} alt="Print preview of the selected photo" />
              ) : (
                <div className="print-preview-placeholder">
                  <span>{image ? "Preparing preview…" : "Your paper preview will appear here"}</span>
                </div>
              )}
            </div>
          </div>
          <div className="print-preview-footer">
            <label className="print-check-control">
              <input
                type="checkbox"
                checked={softProof}
                onChange={(event) => setSoftProof(event.target.checked)}
              />
              Soft proof
            </label>
            <span className="print-muted-copy">
              Soft proof is an approximation, not a guarantee of the final print.
            </span>
          </div>
          {previewPending && (
            <p className="print-inline-status" role="status">
              <RefreshCw size={14} aria-hidden /> Preview updating — printing is paused until it is current.
            </p>
          )}
          {previewError && <p className="print-warning" role="alert">{previewError}</p>}
          {preview?.gamutWarnings.length ? (
            <ul className="print-warning-list" aria-label="Out-of-gamut warnings">
              {preview.gamutWarnings.map((warning) => <li key={warning}>{warning}</li>)}
            </ul>
          ) : null}
          {image && (
            <div className="print-image-metadata">
              <h3>Image details</h3>
              <p>
                {image.fileName} · {image.widthPx} × {image.heightPx} px · {image.colorMode}, {image.bitDepth}-bit
              </p>
              <p>
                {image.embeddedProfileName
                  ? `Embedded profile: ${image.embeddedProfileName}`
                  : "No embedded profile; sRGB is assumed."}
              </p>
            </div>
          )}
        </section>

        <section className="print-settings-panel" aria-labelledby="print-settings-heading">
          <div className="print-panel-heading">
            <div>
              <p className="eyebrow">Configure</p>
              <h2 id="print-settings-heading">Print setup</h2>
            </div>
          </div>
          <fieldset className="print-settings-fields" disabled={disconnected}>
            <legend className="print-visually-hidden">Printer and print settings</legend>
            <label className="print-field">
              <span>Printer</span>
              <select
                value={settings?.printerName ?? ""}
                onChange={(event) => void changePrinter(event.target.value)}
                aria-label="Printer"
              >
                {printers.length === 0 && <option value="">No printer available</option>}
                {printers.map((printer) => (
                  <option key={printer.name} value={printer.name}>
                    {printer.name}{printer.isDefault ? " · Default" : ""}
                  </option>
                ))}
              </select>
            </label>

            {presets.length > 0 && (
              <label className="print-field">
                <span>Saved preset</span>
                <select
                  value=""
                  onChange={(event) => {
                    const selected = presets.find((preset) => preset.id === event.target.value);
                    if (selected) setSettings({ ...selected.settings });
                  }}
                  aria-label="Saved preset"
                >
                  <option value="">Choose a preset</option>
                  {presets.map((preset) => <option key={preset.id} value={preset.id}>{preset.name}</option>)}
                </select>
              </label>
            )}

            <div className="print-field-pair">
              <label className="print-field">
                <span>Paper size</span>
                <select
                  value={settings?.paperSizeId ?? ""}
                  onChange={(event) => updateSettings({ paperSizeId: event.target.value })}
                  aria-label="Paper size"
                >
                  {capabilities?.paperSizes.map((option) => (
                    <option key={option.id} value={option.id}>{option.label}</option>
                  ))}
                </select>
              </label>
              <label className="print-field">
                <span>Output profile</span>
                <select
                  value={settings?.profileId ?? ""}
                  onChange={(event) => updateSettings({ profileId: event.target.value || null })}
                  aria-label="Output profile"
                >
                  <option value="">Driver default</option>
                  {profiles.map((profile) => <option key={profile.id} value={profile.id}>{profile.name}</option>)}
                </select>
              </label>
            </div>

            <div className="print-field-pair">
              <label className="print-field">
                <span>Width (mm)</span>
                <input
                  type="number"
                  min="1"
                  value={settings?.widthMm ?? ""}
                  onChange={(event) => updateSettings({ widthMm: Number(event.target.value) })}
                  aria-label="Width (mm)"
                />
              </label>
              <label className="print-field">
                <span>Height (mm)</span>
                <input
                  type="number"
                  min="1"
                  value={settings?.heightMm ?? ""}
                  onChange={(event) => updateSettings({ heightMm: Number(event.target.value) })}
                  aria-label="Height (mm)"
                />
              </label>
            </div>

            <label className="print-field">
              <span>Fit mode</span>
              <select
                value={settings?.fitMode ?? "fit"}
                onChange={(event) => updateSettings({ fitMode: event.target.value as PrintSettings["fitMode"] })}
                aria-label="Fit mode"
              >
                <option value="fit">Fit</option>
                <option value="fill">Fill</option>
                <option value="stretch">Stretch</option>
              </select>
            </label>

            <div className="print-field-pair">
              <label className="print-field">
                <span>Media type</span>
                <select
                  value={settings?.mediaTypeId ?? ""}
                  onChange={(event) => updateSettings({ mediaTypeId: event.target.value })}
                  aria-label="Media type"
                >
                  {capabilities?.mediaTypes.map((option) => (
                    <option key={option.id} value={option.id}>{option.label}</option>
                  ))}
                </select>
              </label>
              <label className="print-field">
                <span>Quality</span>
                <select
                  value={settings?.qualityId ?? ""}
                  onChange={(event) => updateSettings({ qualityId: event.target.value })}
                  aria-label="Quality"
                >
                  {capabilities?.qualityLevels.map((option) => (
                    <option key={option.id} value={option.id}>{option.label}</option>
                  ))}
                </select>
              </label>
            </div>

            <label className="print-check-control">
              <input
                type="checkbox"
                checked={settings?.borderless ?? false}
                disabled={!capabilities?.supportsBorderless}
                onChange={(event) => updateSettings({ borderless: event.target.checked })}
                aria-label="Borderless"
              />
              Borderless
            </label>
            {!capabilities?.supportsBorderless && (
              <p className="print-muted-copy">Borderless printing is not supported by this printer.</p>
            )}

            <div className="print-field-pair">
              <label className="print-field">
                <span>Rendering intent</span>
                <select
                  value={settings?.renderingIntent ?? "perceptual"}
                  onChange={(event) => updateSettings({ renderingIntent: event.target.value as PrintSettings["renderingIntent"] })}
                  aria-label="Rendering intent"
                >
                  <option value="perceptual">Perceptual</option>
                  <option value="relative_colorimetric">Relative colorimetric</option>
                  <option value="saturation">Saturation</option>
                  <option value="absolute_colorimetric">Absolute colorimetric</option>
                </select>
              </label>
              <label className="print-field">
                <span>Color owner</span>
                <select
                  value={settings?.colorOwner ?? ""}
                  onChange={(event) => updateSettings({ colorOwner: event.target.value as PrintSettings["colorOwner"] })}
                  aria-label="Color owner"
                >
                  {(capabilities?.colorOwners ?? []).map((owner) => (
                    <option key={owner} value={owner}>{owner === "app" ? "PhotoMaster" : "Printer driver"}</option>
                  ))}
                </select>
              </label>
            </div>
          </fieldset>

          {preview?.ppi !== undefined && image && settings && (
            <p className={preview.ppi < 240 ? "print-warning" : "print-muted-copy"}>
              {preview.ppi} PPI at this size
              {preview.ppi < 240 ? " — below the 240 PPI guideline; this alone does not block printing." : ""}
            </p>
          )}
          {settings?.colorOwner === "app" && settings.profileId && (
            <p className="print-warning">
              PhotoMaster owns color conversion. Confirm the printer driver will not apply a second conversion.
            </p>
          )}
          {preview?.warnings.map((warning) => (
            <p className="print-muted-copy" key={warning}>{warning}</p>
          ))}
          <button type="button" className="primary print-submit" onClick={() => void printPhoto()} disabled={!canPrint}>
            <Printer size={16} aria-hidden />
            Print photo
          </button>
          {!canPrint && (
            <p className="print-muted-copy">
              {!image
                ? "Choose a photo after connecting to enable printing."
                : previewPending || !currentPreview
                  ? "Wait for a current preview before printing."
                  : "Connect the agent and complete the required print settings first."}
            </p>
          )}
          {job && (
            <div className="print-job-status" aria-live="polite">
              <p role="status">
                {job.status === "completed"
                  ? "Print job completed."
                  : job.status === "failed"
                    ? `Print job failed. ${job.errorMessage ?? "Check the printer and try again."}`
                    : `Print job ${job.status}: ${job.progressPercent}%`}
              </p>
              {(job.status === "queued" || job.status === "printing") && (
                <progress value={job.progressPercent} max={100} aria-label={`Print progress ${job.progressPercent}%`} />
              )}
              {job.canCancel && (
                <button type="button" className="secondary small-button" onClick={() => void cancelJob()}>
                  Cancel print job
                </button>
              )}
            </div>
          )}
          <div className="print-recent-jobs">
            <h3>Recent local print jobs</h3>
            {recentJobs.length === 0 ? (
              <p className="print-muted-copy">No recent print jobs from this local agent.</p>
            ) : (
              <ul>
                {recentJobs.map((entry, index) => (
                  <li key={`${entry.timestamp}-${index}`}>
                    {entry.imageFileName} · {entry.printerName} · {entry.jobStatus}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}
