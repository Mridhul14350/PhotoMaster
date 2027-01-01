import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, Printer, RefreshCw, Upload } from "lucide-react";
import { createPrintApi, PrintApiError, type PrintApi } from "./api.js";
import {
  clearSavedPrintAgentConnection,
  normalizePrintAgentApiUrl,
  PrintAgentConnectionError,
  readSavedPrintAgentConnection,
  savePrintAgentConnection,
  type PrintAgentConnection,
} from "./agent.js";
import type {
  ImageMetadata,
  CropRect,
  PhotoSize,
  PrintPhoto,
  PreviewResult,
  PrintJob,
  PrintLogEntry,
  PrintPreset,
  PrintSettings,
  BorderlessExpansionOption,
  ColorModeCapability,
  HighSpeedCapability,
  SheetLayout,
  PrinterCapabilities,
  PrinterSummary,
  Profile,
  PageMargins,
} from "./types.js";
import "./print.css";

type ConnectionState = "disconnected" | "connecting" | "connected" | "error";
type PaperOrientation = "portrait" | "landscape";
type OrientationMode = "auto" | PaperOrientation;
type CropRatioMode = "original" | "1:1" | "3:2" | "4:3" | "5:7" | "custom";
const ZERO_MARGINS: PageMargins = { topMm: 0, rightMm: 0, bottomMm: 0, leftMm: 0 };
type BatchPhoto = {
  id: number;
  file: File;
  image: ImageMetadata | null;
  crop: CropRect | null;
  cropRatioMode: CropRatioMode;
  customRatio: string;
  status: "pending" | "uploading" | "ready" | "queued" | "printing" | "completed" | "failed" | "unknown";
  error: string;
};

const cropAspectRatio = (photo: BatchPhoto): number | null => {
  if (!photo.image) return null;
  const ratio = photo.cropRatioMode === "original"
    ? photo.image.widthPx / photo.image.heightPx
    : photo.cropRatioMode === "1:1"
      ? 1
      : photo.cropRatioMode === "3:2"
        ? 3 / 2
        : photo.cropRatioMode === "4:3"
          ? 4 / 3
          : photo.cropRatioMode === "5:7"
            ? 5 / 7
            : Number(photo.customRatio);
  return Number.isFinite(ratio) && ratio > 0 ? ratio : null;
};
const fitCropToAspectRatio = (
  crop: CropRect,
  source: ImageMetadata,
  ratio: number,
): CropRect => {
  let width = crop.width;
  let height = crop.height;
  if (width / height > ratio) width = height * ratio;
  else height = width / ratio;
  const x = crop.x + (crop.width - width) / 2;
  const y = crop.y + (crop.height - height) / 2;
  return {
    x: Math.max(0, Math.min(source.widthPx - width, x)),
    y: Math.max(0, Math.min(source.heightPx - height, y)),
    width,
    height,
  };
};
const previewKey = (
  imageId: string,
  settings: PrintSettings,
  softProof: boolean,
  crop: CropRect | null,
  cropAspectRatio: number | null,
  cropRatioMode: CropRatioMode | null,
  customRatio: string | null,
) => JSON.stringify({ imageId, settings, softProof, crop, cropAspectRatio, cropRatioMode, customRatio });
const capabilityContextKey = (settings: PrintSettings) =>
  JSON.stringify([settings.printerName, settings.paperSizeId, settings.mediaTypeId]);
const hasSupportedBorderlessSelection = (
  capabilities: PrinterCapabilities,
  settings: PrintSettings,
) =>
  capabilities.supportsBorderless &&
  settings.paperSizeId === capabilities.borderlessPaperSizeId &&
  settings.mediaTypeId === capabilities.borderlessMediaTypeId &&
  (capabilities.borderlessExpansions ?? []).some((option) =>
    option.id === settings.borderlessExpansionId &&
    typeof option.amountMm === "number" &&
    Number.isFinite(option.amountMm) &&
    option.amountMm > 0 &&
    option.amountMm === settings.borderlessExpansionMm
  );
const isHighSpeedCapability = (value: unknown): value is HighSpeedCapability =>
  typeof value === "object" &&
  value !== null &&
  "enabledOptionId" in value &&
  typeof value.enabledOptionId === "string" &&
  value.enabledOptionId.length > 0 &&
  "disabledOptionId" in value &&
  typeof value.disabledOptionId === "string" &&
  value.disabledOptionId.length > 0 &&
  value.enabledOptionId !== value.disabledOptionId &&
  "defaultEnabled" in value &&
  typeof value.defaultEnabled === "boolean";
const hasSupportedHighSpeedSelection = (
  capabilities: PrinterCapabilities,
  settings: PrintSettings,
) => settings.highSpeed == null || isHighSpeedCapability(capabilities.highSpeed);
const hasColorAndBlackAndWhite = (capability: ColorModeCapability | null | undefined) =>
  !!capability &&
  capability.modes.some((mode) => mode.semanticLabel === "Color") &&
  capability.modes.some((mode) => mode.semanticLabel === "Black and white");
const hasSupportedColorModeSelection = (
  capabilities: PrinterCapabilities,
  settings: PrintSettings,
) =>
  settings.colorModeId == null ||
  (
    hasColorAndBlackAndWhite(capabilities.colorMode) &&
    !!capabilities.colorMode?.modes.some((mode) => mode.id === settings.colorModeId)
  );
const sheetPreviewKey = (
  settings: PrintSettings,
  softProof: boolean,
  photos: PrintPhoto[],
  sheet: SheetLayout,
) => JSON.stringify({ settings, softProof, photos, sheet });
const selectedOrientationMode = (settings: PrintSettings): OrientationMode =>
  settings.orientationMode ?? (settings.widthMm > settings.heightMm ? "landscape" : "portrait");
const paperOrientation = (
  settings: PrintSettings,
  image: ImageMetadata | null,
  crop: CropRect | null,
): PaperOrientation => {
  const mode = selectedOrientationMode(settings);
  if (mode !== "auto") return mode;
  if (!image) return settings.widthMm > settings.heightMm ? "landscape" : "portrait";
  const sourceWidth = crop?.width ?? image.widthPx;
  const sourceHeight = crop?.height ?? image.heightPx;
  const width = Math.min(settings.widthMm, settings.heightMm);
  const height = Math.max(settings.widthMm, settings.heightMm);
  const margins = settings.margins ?? ZERO_MARGINS;
  const sourceRatio = sourceWidth / sourceHeight;
  const portraitRatio =
    (width - margins.leftMm - margins.rightMm) /
    (height - margins.topMm - margins.bottomMm);
  const landscapeRatio =
    (height - margins.leftMm - margins.rightMm) /
    (width - margins.topMm - margins.bottomMm);
  const score = (pageRatio: number) =>
    Math.min(sourceRatio / pageRatio, pageRatio / sourceRatio);
  return score(landscapeRatio) > score(portraitRatio) ? "landscape" : "portrait";
};

function messageOf(error: unknown): string {
  if (error instanceof PrintApiError) return error.message;
  return error instanceof Error ? error.message : "The local Print Agent could not be reached.";
}

function connectionFailureCode(error: unknown): string {
  if (error instanceof PrintApiError) {
    if (error.code && /^[A-Z0-9_]{1,48}$/.test(error.code)) return error.code;
    return error.status === null ? "LOCAL_API_UNAVAILABLE" : `HTTP_${error.status}`;
  }
  if (error instanceof PrintAgentConnectionError) return error.code;
  if (error instanceof TypeError) return "INVALID_CONNECTION";
  return "CONNECTION_FAILED";
}

function getSessionStorage(): Storage {
  try {
    return window.sessionStorage;
  } catch (cause) {
    throw new PrintAgentConnectionError(
      "STORAGE_UNAVAILABLE",
      "This tab cannot access saved Print Agent connections.",
      { cause },
    );
  }
}

export function PrintStudio() {
  const [connection, setConnection] = useState<ConnectionState>("disconnected");
  const [apiBaseUrl, setApiBaseUrl] = useState("");
  const [connectionToken, setConnectionToken] = useState("");
  const [connectionMessage, setConnectionMessage] = useState(
    "Print Agent not connected. Printing requires the PhotoMaster Print Agent on this Windows computer. Your photo stays on this device.",
  );
  const [api, setApi] = useState<PrintApi | null>(null);
  const [printers, setPrinters] = useState<PrinterSummary[]>([]);
  const [capabilities, setCapabilities] = useState<PrinterCapabilities | null>(null);
  const [loadedCapabilityContext, setLoadedCapabilityContext] = useState<string | null>(null);
  const [photoSizes, setPhotoSizes] = useState<PhotoSize[]>([]);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [presets, setPresets] = useState<PrintPreset[]>([]);
  const [recentJobs, setRecentJobs] = useState<PrintLogEntry[]>([]);
  const [queueJobs, setQueueJobs] = useState<PrintJob[]>([]);
  const [queueRefreshing, setQueueRefreshing] = useState(false);
  const [queueActionJobId, setQueueActionJobId] = useState<string | null>(null);
  const [settings, setSettings] = useState<PrintSettings | null>(null);
  const [marginsLinked, setMarginsLinked] = useState(true);
  const [image, setImage] = useState<ImageMetadata | null>(null);
  const [preview, setPreview] = useState<PreviewResult | null>(null);
  const [previewSettingsKey, setPreviewSettingsKey] = useState("");
  const [previewPending, setPreviewPending] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const [softProof, setSoftProof] = useState(true);
  const [job, setJob] = useState<PrintJob | null>(null);
  const [actionError, setActionError] = useState("");
  const [photos, setPhotos] = useState<BatchPhoto[]>([]);
  const [outputMode, setOutputMode] = useState<"single" | "n-up">("single");
  const [photoSizeId, setPhotoSizeId] = useState("");
  const [photosPerPage, setPhotosPerPage] = useState("");
  const [previewPageIndex, setPreviewPageIndex] = useState(0);
  const [batchBusy, setBatchBusy] = useState(false);
  const [batchPaused, setBatchPaused] = useState(false);
  const [uploadPaused, setUploadPaused] = useState(false);
  const attemptId = useRef(0);
  const capabilityAttemptId = useRef(0);
  const colorModeSaveQueue = useRef<Promise<void>>(Promise.resolve());
  const colorModeSaveAttemptId = useRef(0);
  const lastSavedColorModes = useRef(new Map<string, string | null>());
  const photoFileRef = useRef<HTMLInputElement>(null);
  const photoIdRef = useRef(0);
  const batchBusyRef = useRef(false);
  const activePhoto = photos.find((photo) => photo.image?.id === image?.id);
  const activeCrop = activePhoto?.crop ?? null;
  const activeCropAspectRatio = activePhoto ? cropAspectRatio(activePhoto) : null;
  const sheetPhotos: PrintPhoto[] = photos.map((photo) => {
    const ratio = cropAspectRatio(photo);
    return {
      imageId: photo.image?.id ?? "",
      crop: photo.crop,
      ...(ratio === null ? {} : { cropAspectRatio: ratio }),
    };
  });
  const sheetSelection: SheetLayout | null = photoSizeId
    ? { photoSizeId, photosPerPage: photosPerPage ? Number(photosPerPage) : null }
    : null;
  const sheetReady =
    photos.length > 0 &&
    photos.every((photo) =>
      photo.image &&
      photo.crop &&
      cropAspectRatio(photo) !== null &&
      photo.status !== "uploading" &&
      photo.status !== "pending" &&
      photo.status !== "queued" &&
      photo.status !== "printing" &&
      photo.status !== "unknown"
    );
  const currentSheetPreviewKey =
    settings && sheetSelection
      ? sheetPreviewKey(settings, softProof, sheetPhotos, sheetSelection)
      : "";

  const saveColorModeSettings = (
    client: NonNullable<typeof api>,
    next: PrintSettings,
    restoreLastSavedOnFailure: boolean,
  ) => {
    const saveAttempt = ++colorModeSaveAttemptId.current;
    const context = capabilityContextKey(next);
    const save = async () => {
      if (saveAttempt !== colorModeSaveAttemptId.current) return;
      try {
        await client.savePrinterSettings(next.printerName, next);
        lastSavedColorModes.current.set(context, next.colorModeId ?? null);
      } catch (error) {
        if (saveAttempt !== colorModeSaveAttemptId.current) return;
        setActionError(`Could not save color mode setting. ${messageOf(error)}`);
        if (!restoreLastSavedOnFailure) return;
        const colorModeId = lastSavedColorModes.current.get(context) ?? null;
        setSettings((current) => {
          if (
            !current ||
            current.colorModeId !== next.colorModeId ||
            capabilityContextKey(current) !== context
          ) {
            return current;
          }
          return { ...current, colorModeId };
        });
      }
    };
    colorModeSaveQueue.current = colorModeSaveQueue.current.then(save, save);
  };

  const connectWithConnection = useCallback(async (connectionDetails: PrintAgentConnection) => {
    const attempt = ++attemptId.current;
    setConnection("connecting");
    setConnectionMessage("Connecting to the local Print Agent…");
    setActionError("");
    setApi(null);
    ++capabilityAttemptId.current;
    setCapabilities(null);
    setLoadedCapabilityContext(null);
    let stage = "connection";
    try {
      const client = createPrintApi(connectionDetails);
      setApi(client);

      stage = "loading printer data";
      const [availablePrinters, availableProfiles, availablePresets, logs, queuedJobs, availablePhotoSizes] = await Promise.all([
        client.listPrinters(),
        client.listProfiles(),
        client.listPresets(),
        client.listPrintLogs(),
        client.listPrintQueue(),
        client.listPhotoSizes(),
      ]);
      if (attempt !== attemptId.current) return;

      setPrinters(availablePrinters);
      setProfiles(availableProfiles);
      setPresets(availablePresets);
      setRecentJobs(logs);
      setQueueJobs(queuedJobs);
      setPhotoSizes(availablePhotoSizes);
      const selectedPrinter =
        availablePrinters.find((printer) => printer.isDefault) ?? availablePrinters[0];
      if (selectedPrinter) {
        stage = "loading printer settings";
        const printerSettings = await client.getPrinterSettings(selectedPrinter.name);
        const availableCapabilities = await client.getPrinterCapabilities(
          selectedPrinter.name,
          printerSettings.paperSizeId,
          printerSettings.mediaTypeId,
        );
        if (attempt !== attemptId.current) return;
        setCapabilities(availableCapabilities);
        setLoadedCapabilityContext(capabilityContextKey(printerSettings));
        const highSpeedSupported = hasSupportedHighSpeedSelection(
          availableCapabilities,
          printerSettings,
        );
        const colorModeSupported = hasSupportedColorModeSelection(
          availableCapabilities,
          printerSettings,
        );
        const recoveredSettings = {
          ...printerSettings,
          ...(!highSpeedSupported ? { highSpeed: null } : {}),
          ...(!colorModeSupported ? { colorModeId: null } : {}),
        };
        lastSavedColorModes.current.set(
          capabilityContextKey(printerSettings),
          colorModeSupported ? printerSettings.colorModeId ?? null : null,
        );
        setSettings(recoveredSettings);
        if (!colorModeSupported) {
          setActionError(
            "Color mode selection cleared because the selected paper and media do not report both Color and Black and white.",
          );
          if (printerSettings.colorModeId != null) {
            saveColorModeSettings(client, recoveredSettings, false);
          }
        }
      } else {
        setCapabilities(null);
        setLoadedCapabilityContext(null);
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
      ++capabilityAttemptId.current;
      setCapabilities(null);
      setLoadedCapabilityContext(null);
      setConnection("error");
      setConnectionMessage(
        `Could not connect to the local Print Agent. [${stage}: ${connectionFailureCode(error)}] Check the URL and token, then try again.`,
      );
    }
  }, []);

  useEffect(() => {
    let savedConnection: PrintAgentConnection | null;
    try {
      savedConnection = readSavedPrintAgentConnection(getSessionStorage());
    } catch (error) {
      setConnection("error");
      setConnectionMessage(
        `Could not restore the saved Print Agent connection. [${connectionFailureCode(error)}] Enter the URL and token again.`,
      );
      return;
    }

    if (savedConnection) {
      setApiBaseUrl(savedConnection.apiBaseUrl);
      setConnectionToken(savedConnection.connectionToken);
      void connectWithConnection(savedConnection);
    }

    return () => {
      ++attemptId.current;
      ++capabilityAttemptId.current;
    };
  }, [connectWithConnection]);

  useEffect(() => {
    const margins = settings?.margins;
    setMarginsLinked(
      !margins ||
      margins.topMm === margins.rightMm &&
      margins.topMm === margins.bottomMm &&
      margins.topMm === margins.leftMm,
    );
  }, [settings?.margins]);

  useEffect(() => {
    if (!api || !image || !settings) return;
    if (outputMode === "single" && activePhoto && activeCropAspectRatio === null) {
      setPreview(null);
      setPreviewSettingsKey("");
      setPreviewPending(false);
      return;
    }
    if (outputMode === "n-up" && (!sheetSelection || !sheetReady)) {
      setPreview(null);
      setPreviewSettingsKey("");
      setPreviewPending(false);
      return;
    }
    let active = true;
    const signature = outputMode === "n-up"
      ? currentSheetPreviewKey
      : previewKey(
          image.id,
          settings,
          softProof,
          activeCrop,
          activeCropAspectRatio,
          activePhoto?.cropRatioMode ?? null,
          activePhoto?.customRatio ?? null,
        );
    setPreviewPending(true);
    setPreviewError("");
    const rendering = outputMode === "n-up"
      ? api.renderSheetPreview(image.id, settings, softProof, sheetPhotos, sheetSelection!)
      : api.renderPreview(
          image.id,
          settings,
          softProof,
          activeCrop ?? undefined,
          activeCropAspectRatio ?? undefined,
        );
    void rendering
      .then((result) => {
        if (!active) return;
        setPreview(result);
        setPreviewSettingsKey(signature);
        setPreviewPageIndex(0);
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
  }, [
    api,
    image,
    settings,
    softProof,
    activeCrop,
    activeCropAspectRatio,
    activePhoto?.cropRatioMode,
    activePhoto?.customRatio,
    outputMode,
    sheetSelection?.photoSizeId,
    sheetSelection?.photosPerPage,
    sheetReady,
    currentSheetPreviewKey,
  ]);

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

  useEffect(() => {
    if (!api) return;
    let active = true;
    let timer = 0;
    const poll = async () => {
      try {
        const latest = await api.listPrintQueue();
        if (active) setQueueJobs(latest);
      } catch (error) {
        if (active) setActionError(`Could not refresh the print queue. ${messageOf(error)}`);
      } finally {
        if (active) timer = window.setTimeout(() => void poll(), 1500);
      }
    };
    void poll();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [api]);

  const startConnection = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (connection === "connecting") return;
    try {
      const connectionDetails = {
        apiBaseUrl: normalizePrintAgentApiUrl(apiBaseUrl),
        connectionToken,
      };
      savePrintAgentConnection(getSessionStorage(), connectionDetails);
      setApiBaseUrl(connectionDetails.apiBaseUrl);
      void connectWithConnection(connectionDetails);
    } catch (error) {
      setApi(null);
      setConnection("error");
      setConnectionMessage(
        `Could not save the Print Agent connection. [${connectionFailureCode(error)}] Check the URL and token, then try again.`,
      );
    }
  };

  const disconnect = () => {
    if (batchBusyRef.current) return;
    ++attemptId.current;
    setApi(null);
    try {
      clearSavedPrintAgentConnection(getSessionStorage());
    } catch (error) {
      setConnection("error");
      setConnectionMessage(
        `Could not clear the saved Print Agent connection. [${connectionFailureCode(error)}]`,
      );
      return;
    }

    setApiBaseUrl("");
    setConnectionToken("");
    setConnection("disconnected");
    setConnectionMessage("Print Agent disconnected. The saved URL and token were cleared from this tab.");
    setPrinters([]);
    setCapabilities(null);
    setLoadedCapabilityContext(null);
    setProfiles([]);
    setPresets([]);
    setRecentJobs([]);
    setQueueJobs([]);
    setSettings(null);
    setImage(null);
    setPhotos([]);
    setOutputMode("single");
    setPhotoSizeId("");
    setPhotosPerPage("");
    setBatchPaused(false);
    setUploadPaused(false);
    setPreview(null);
    setPreviewSettingsKey("");
    setJob(null);
  };

  const uploadPhotos = async (items: BatchPhoto[]) => {
    if (!api || items.length === 0 || batchBusyRef.current) return;
    batchBusyRef.current = true;
    setBatchBusy(true);
    let selectFirstUploadedImage = !image;
    try {
      for (const item of items) {
        setPhotos((current) => current.map((photo) =>
          photo.id === item.id ? { ...photo, status: "uploading", error: "" } : photo
        ));
        try {
          const uploaded = await api.uploadImage(item.file);
          setPhotos((current) => current.map((photo) =>
            photo.id === item.id ? {
              ...photo,
              image: uploaded,
              crop: { x: 0, y: 0, width: uploaded.widthPx, height: uploaded.heightPx },
              status: "ready",
              error: "",
            } : photo
          ));
          if (selectFirstUploadedImage) {
            selectFirstUploadedImage = false;
            setImage(uploaded);
            setPreview(null);
            setPreviewSettingsKey("");
          }
        } catch (error) {
          setPhotos((current) => current.map((photo) =>
            photo.id === item.id ? { ...photo, status: "failed", error: messageOf(error) } : photo
          ));
          setUploadPaused(true);
          break;
        }
      }
    } finally {
      batchBusyRef.current = false;
      setBatchBusy(false);
    }
  };

  const choosePhotos = async (files: FileList) => {
    if (!api || batchBusyRef.current) return;
    const selectedFiles = Array.from(files);
    if (selectedFiles.length === 0) return;
    setActionError("");
    const items: BatchPhoto[] = selectedFiles.map((file) => ({
      id: ++photoIdRef.current,
      file,
      image: null,
      crop: null,
      cropRatioMode: "original",
      customRatio: "1",
      status: "pending",
      error: "",
    }));
    setPhotos((current) => [...current, ...items]);
    void uploadPhotos(items);
  };

  const movePhoto = (id: number, direction: -1 | 1) => {
    if (batchBusyRef.current) return;
    setPhotos((current) => {
      const index = current.findIndex((photo) => photo.id === id);
      const target = index + direction;
      if (index < 0 || target < 0 || target >= current.length) return current;
      const next = [...current];
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
  };

  const removePhoto = (id: number) => {
    if (batchBusyRef.current) return;
    const removed = photos.find((photo) => photo.id === id);
    setPhotos((current) => current.filter((photo) => photo.id !== id));
    if (removed?.image?.id === image?.id) {
      setImage(photos.find((photo) => photo.id !== id && photo.image)?.image ?? null);
      setPreview(null);
      setPreviewSettingsKey("");
    }
  };

  const changePrinter = async (printerName: string) => {
    if (!api) return;
    const request = ++capabilityAttemptId.current;
    setActionError("");
    setPreview(null);
    setPreviewSettingsKey("");
    setSettings(null);
    setCapabilities(null);
    setLoadedCapabilityContext(null);
    try {
      const nextSettings = await api.getPrinterSettings(printerName);
      const nextCapabilities = await api.getPrinterCapabilities(
        printerName,
        nextSettings.paperSizeId,
        nextSettings.mediaTypeId,
      );
      if (request !== capabilityAttemptId.current) return;
      setCapabilities(nextCapabilities);
      setLoadedCapabilityContext(capabilityContextKey(nextSettings));
      const highSpeedSupported = hasSupportedHighSpeedSelection(nextCapabilities, nextSettings);
      const colorModeSupported = hasSupportedColorModeSelection(nextCapabilities, nextSettings);
      const recoveredSettings = {
        ...nextSettings,
        ...(!highSpeedSupported ? { highSpeed: null } : {}),
        ...(!colorModeSupported ? { colorModeId: null } : {}),
      };
      lastSavedColorModes.current.set(
        capabilityContextKey(nextSettings),
        colorModeSupported ? nextSettings.colorModeId ?? null : null,
      );
      setSettings(recoveredSettings);
      if (!colorModeSupported) {
        setActionError(
          "Color mode selection cleared because the selected paper and media do not report both Color and Black and white.",
        );
        if (nextSettings.colorModeId != null) {
          saveColorModeSettings(api, recoveredSettings, false);
        }
      }
    } catch (error) {
      if (request !== capabilityAttemptId.current) return;
      setActionError(`Could not load settings for ${printerName}. ${messageOf(error)}`);
    }
  };

  const updateSettings = (change: Partial<PrintSettings>) => {
    if (!settings) return;
    let next = { ...settings, ...change };
    const capabilityContextChanged =
      (change.printerName !== undefined && change.printerName !== settings.printerName) ||
      (change.paperSizeId !== undefined && change.paperSizeId !== settings.paperSizeId) ||
      (change.mediaTypeId !== undefined && change.mediaTypeId !== settings.mediaTypeId);
    setSettings(next);
    if (change.colorModeId !== undefined && api) {
      saveColorModeSettings(api, next, true);
    }
    if (!capabilityContextChanged) return;

    setLoadedCapabilityContext(null);
    const request = ++capabilityAttemptId.current;
    const client = api;
    if (!client) return;
    const context = capabilityContextKey(next);
    void client.getPrinterCapabilities(
      next.printerName,
      next.paperSizeId,
      next.mediaTypeId,
    ).then((nextCapabilities) => {
      if (request !== capabilityAttemptId.current) return;
      setCapabilities(nextCapabilities);
      setLoadedCapabilityContext(context);
      const borderlessSupported = hasSupportedBorderlessSelection(nextCapabilities, next);
      const highSpeedSupported = hasSupportedHighSpeedSelection(nextCapabilities, next);
      const colorModeSupported = hasSupportedColorModeSelection(nextCapabilities, next);
      if (borderlessSupported && highSpeedSupported && colorModeSupported) return;

      setSettings((current) => {
        if (!current || capabilityContextKey(current) !== context) return current;
        const keepBorderless = hasSupportedBorderlessSelection(nextCapabilities, current);
        const keepHighSpeed = hasSupportedHighSpeedSelection(nextCapabilities, current);
        const keepColorMode = hasSupportedColorModeSelection(nextCapabilities, current);
        if (keepBorderless && keepHighSpeed && keepColorMode) return current;
        return {
          ...current,
          ...(!keepBorderless ? {
            borderless: false,
            borderlessExpansionId: null,
            borderlessExpansionMm: null,
          } : {}),
          ...(!keepHighSpeed ? { highSpeed: null } : {}),
          ...(!keepColorMode ? { colorModeId: null } : {}),
        };
      });
      const clearedSelections = [];
      if (next.highSpeed != null && !highSpeedSupported) {
        clearedSelections.push("High speed / bidirectional");
      }
      if (next.borderless && !borderlessSupported) {
        clearedSelections.push("Borderless");
      }
      if (next.colorModeId != null && !colorModeSupported) {
        clearedSelections.push("Color mode");
      }
      if (clearedSelections.length) {
        setActionError(
          `${clearedSelections.map((selection) => `${selection} selection cleared`).join("; ")} because the new paper and media do not report matching driver capabilities.`,
        );
      }
    }).catch((error: unknown) => {
      if (request !== capabilityAttemptId.current) return;
      setLoadedCapabilityContext(null);
      setSettings((current) => {
        if (!current || capabilityContextKey(current) !== context) return current;
        if (
          !current.borderless &&
          current.borderlessExpansionId === null &&
          current.borderlessExpansionMm === null &&
          current.highSpeed == null &&
          current.colorModeId == null
        ) {
          return current;
        }
        return {
          ...current,
          borderless: false,
          borderlessExpansionId: null,
          borderlessExpansionMm: null,
          highSpeed: null,
          colorModeId: null,
        };
      });
      setActionError(`Could not refresh printer capabilities. ${messageOf(error)}`);
    });
  };

  const updateOrientation = (orientation: OrientationMode) => {
    setSettings((current) => {
      if (!current) return current;
      if (orientation === "auto") {
        return { ...current, orientationMode: "auto" };
      }
      const shortSide = Math.min(current.widthMm, current.heightMm);
      const longSide = Math.max(current.widthMm, current.heightMm);
      return {
        ...current,
        widthMm: orientation === "landscape" ? longSide : shortSide,
        heightMm: orientation === "landscape" ? shortSide : longSide,
        orientationMode: orientation,
      };
    });
  };

  const updateMargin = (side: keyof PageMargins, value: number) => {
    if (!settings) return;
    const current = settings.margins ?? ZERO_MARGINS;
    updateSettings({
      margins: marginsLinked
        ? { topMm: value, rightMm: value, bottomMm: value, leftMm: value }
        : { ...current, [side]: value },
    });
  };

  const linkPageMargins = (linked: boolean) => {
    setMarginsLinked(linked);
    if (!linked || !settings) return;
    const topMm = settings.margins?.topMm ?? 0;
    updateSettings({
      margins: { topMm, rightMm: topMm, bottomMm: topMm, leftMm: topMm },
    });
  };

  const currentPreview =
    !!preview &&
    !!settings &&
    !previewPending &&
    previewSettingsKey === (
      outputMode === "n-up"
        ? currentSheetPreviewKey
        : previewKey(
            image?.id ?? "",
            settings,
            softProof,
            activeCrop,
            activeCropAspectRatio,
            activePhoto?.cropRatioMode ?? null,
            activePhoto?.customRatio ?? null,
          )
    );
  const capabilitiesMatchSettings = !!(
    settings &&
    capabilities &&
    loadedCapabilityContext === capabilityContextKey(settings)
  );
  const currentBorderlessSupported = !!(
    settings &&
    capabilitiesMatchSettings &&
    capabilities?.supportsBorderless &&
    settings.paperSizeId === capabilities.borderlessPaperSizeId &&
    settings.mediaTypeId === capabilities.borderlessMediaTypeId
  );
  const currentHighSpeed =
    capabilitiesMatchSettings && isHighSpeedCapability(capabilities?.highSpeed)
      ? capabilities.highSpeed
      : null;
  const currentColorMode =
    capabilitiesMatchSettings && hasColorAndBlackAndWhite(capabilities?.colorMode)
      ? capabilities.colorMode
      : null;
  const blackAndWhiteModeCount = currentColorMode?.modes.filter(
    (mode) => mode.semanticLabel === "Black and white",
  ).length ?? 0;
  const borderlessOptions: BorderlessExpansionOption[] = currentBorderlessSupported
    ? (capabilities?.borderlessExpansions ?? []).filter((option) =>
        typeof option.amountMm === "number" &&
        Number.isFinite(option.amountMm) &&
        option.amountMm > 0
      )
    : [];
  const selectedBorderlessOption = borderlessOptions.find(
    (option) =>
      option.id === settings?.borderlessExpansionId &&
      option.amountMm === settings?.borderlessExpansionMm,
  );
  const borderlessReady = !settings?.borderless || !!selectedBorderlessOption;
  const highSpeedReady =
    settings?.highSpeed == null ||
    (typeof settings.highSpeed === "boolean" && currentHighSpeed !== null);
  const colorModeReady =
    settings?.colorModeId == null ||
    (
      !!currentColorMode &&
      currentColorMode.modes.some((mode) => mode.id === settings.colorModeId)
    );
  const readyCropRatiosValid = photos
    .filter((photo) => photo.status === "ready")
    .every((photo) => cropAspectRatio(photo) !== null);
  const canPrint =
    connection === "connected" &&
    !!api &&
    capabilitiesMatchSettings &&
    !!image &&
    !!settings &&
    !!settings.printerName &&
    !!settings.paperSizeId &&
    settings.widthMm > 0 &&
    settings.heightMm > 0 &&
    !!settings.mediaTypeId &&
    !!settings.qualityId &&
    !!settings.colorOwner &&
    borderlessReady &&
    highSpeedReady &&
    colorModeReady &&
    !batchBusy &&
    readyCropRatiosValid &&
    (outputMode === "n-up"
      ? sheetReady && !!sheetSelection
      : photos.some((photo) => photo.status === "ready")) &&
    currentPreview;

  const changeCrop = (change: (crop: CropRect, image: ImageMetadata) => CropRect) => {
    if (!activePhoto?.image || !activePhoto.crop || batchBusyRef.current) return;
    const selectedImage = activePhoto.image;
    setPhotos((current) => current.map((photo) =>
      photo.id === activePhoto.id
        ? { ...photo, crop: change(photo.crop ?? activePhoto.crop!, selectedImage) }
        : photo
    ));
  };
  const moveCrop = (dx: number, dy: number) => changeCrop((crop, source) => ({
    ...crop,
    x: Math.max(0, Math.min(source.widthPx - crop.width, crop.x + dx)),
    y: Math.max(0, Math.min(source.heightPx - crop.height, crop.y + dy)),
  }));
  const resizeCrop = (factor: number) => changeCrop((crop, source) => {
    const ratio = activePhoto ? cropAspectRatio(activePhoto) : null;
    if (ratio === null) return crop;
    let width = crop.width * factor;
    let height = width / ratio;
    const scale = Math.min(1, source.widthPx / width, source.heightPx / height);
    width *= scale;
    height *= scale;
    const x = Math.max(0, Math.min(source.widthPx - width, crop.x + (crop.width - width) / 2));
    const y = Math.max(0, Math.min(source.heightPx - height, crop.y + (crop.height - height) / 2));
    return { x, y, width, height };
  });
  const setCropRatioMode = (mode: CropRatioMode) => {
    if (!activePhoto?.image || !activePhoto.crop || batchBusyRef.current) return;
    const ratio = cropAspectRatio({ ...activePhoto, cropRatioMode: mode });
    setPhotos((current) => current.map((photo) =>
      photo.id === activePhoto.id
        ? {
            ...photo,
            cropRatioMode: mode,
            crop: ratio === null
              ? photo.crop
              : fitCropToAspectRatio(activePhoto.crop!, activePhoto.image!, ratio),
          }
        : photo
    ));
  };
  const setCustomCropRatio = (value: string) => {
    if (!activePhoto?.image || !activePhoto.crop || batchBusyRef.current) return;
    const ratio = cropAspectRatio({
      ...activePhoto,
      cropRatioMode: "custom",
      customRatio: value,
    });
    setPhotos((current) => current.map((photo) =>
      photo.id === activePhoto.id
        ? {
            ...photo,
            cropRatioMode: "custom",
            customRatio: value,
            crop: ratio === null
              ? photo.crop
              : fitCropToAspectRatio(activePhoto.crop!, activePhoto.image!, ratio),
          }
        : photo
    ));
  };

  const runBatch = async (photoIds: number[]) => {
    if (!api || !settings || !image || !currentPreview || batchBusyRef.current) return;
    batchBusyRef.current = true;
    setBatchBusy(true);
    setBatchPaused(false);
    setActionError("");
    try {
      for (const id of photoIds) {
        let photo = photos.find((item) => item.id === id);
        if (!photo) continue;
        try {
          if (!photo.image) {
            setPhotos((current) => current.map((item) =>
              item.id === id ? { ...item, status: "uploading", error: "" } : item
            ));
            const uploaded = await api.uploadImage(photo.file);
            photo = {
              ...photo,
              image: uploaded,
              crop: photo.crop ?? { x: 0, y: 0, width: uploaded.widthPx, height: uploaded.heightPx },
            };
            setPhotos((current) => current.map((item) =>
              item.id === id ? { ...item, image: uploaded, crop: photo!.crop, status: "queued", error: "" } : item
            ));
          } else {
            setPhotos((current) => current.map((item) =>
              item.id === id ? { ...item, status: "queued", error: "" } : item
            ));
          }
          const created = await api.createPrintJob(
            photo.image!.id,
            settings,
            photo.crop ?? undefined,
            cropAspectRatio(photo) ?? undefined,
          );
          setJob(created);
          let latest = created;
          while (latest.status === "queued" || latest.status === "printing") {
            setPhotos((current) => current.map((item) =>
              item.id === id ? { ...item, status: "printing" } : item
            ));
            await new Promise((resolve) => window.setTimeout(resolve, 1000));
            latest = await api.getPrintJob(created.id);
            setJob(latest);
          }
          if (latest.status === "unknown") {
            const message = latest.statusMessage ??
              "The print status could not be confirmed. Do not retry until you check the print queue.";
            setPhotos((current) => current.map((item) =>
              item.id === id ? { ...item, status: "unknown", error: message } : item
            ));
            setBatchPaused(true);
            break;
          }
          if (latest.status !== "completed") {
            throw new Error(latest.errorMessage ?? `The print job ${latest.status}.`);
          }
          setPhotos((current) => current.map((item) =>
            item.id === id ? { ...item, status: "completed", error: "" } : item
          ));
        } catch (error) {
          setPhotos((current) => current.map((item) =>
            item.id === id ? { ...item, status: "failed", error: messageOf(error) } : item
          ));
          setBatchPaused(true);
          break;
        }
      }
      void api.listPrintLogs().then(setRecentJobs).catch(() => undefined);
    } finally {
      batchBusyRef.current = false;
      setBatchBusy(false);
    }
  };

  const runSheet = async () => {
    if (!api || !settings || !currentPreview || !sheetSelection || !sheetReady || batchBusyRef.current) return;
    batchBusyRef.current = true;
    setBatchBusy(true);
    setBatchPaused(false);
    setActionError("");
    setPhotos((current) => current.map((photo) => ({
      ...photo,
      status: "queued",
      error: "",
    })));
    try {
      const created = await api.createSheetPrintJob(
        settings,
        sheetPhotos,
        sheetSelection,
      );
      setJob(created);
      let latest = created;
      while (latest.status === "queued" || latest.status === "printing") {
        setPhotos((current) => current.map((photo) => ({ ...photo, status: "printing" })));
        await new Promise((resolve) => window.setTimeout(resolve, 1000));
        latest = await api.getPrintJob(created.id);
        setJob(latest);
      }
      if (latest.status === "unknown") {
        const message = latest.statusMessage ??
          "The print status could not be confirmed. Do not retry until you check the print queue.";
        setActionError(`N-up print status is unknown. ${message}`);
        setPhotos((current) => current.map((photo) => ({
          ...photo,
          status: "unknown",
          error: message,
        })));
        setBatchPaused(true);
        return;
      }
      if (latest.status !== "completed") {
        throw new Error(latest.errorMessage ?? `The print job ${latest.status}.`);
      }
      setPhotos((current) => current.map((photo) => ({ ...photo, status: "completed", error: "" })));
      void api.listPrintLogs().then(setRecentJobs).catch(() => undefined);
    } catch (error) {
      const message = messageOf(error);
      setActionError(`N-up print failed. ${message}`);
      setPhotos((current) => current.map((photo) => ({ ...photo, status: "failed", error: message })));
      setBatchPaused(true);
    } finally {
      batchBusyRef.current = false;
      setBatchBusy(false);
    }
  };

  const retryPhoto = async (id: number) => {
    const photo = photos.find((item) => item.id === id);
    if (!api || !photo || batchBusyRef.current) return;
    if (photo.image) {
      if (image?.id !== photo.image.id || !currentPreview) {
        setImage(photo.image);
        setPreview(null);
        setPreviewSettingsKey("");
        return;
      }
      await runBatch([id]);
      return;
    }

    batchBusyRef.current = true;
    setBatchBusy(true);
    try {
      const uploaded = await api.uploadImage(photo.file);
      setPhotos((current) => current.map((item) =>
        item.id === id ? {
          ...item,
          image: uploaded,
          crop: { x: 0, y: 0, width: uploaded.widthPx, height: uploaded.heightPx },
          status: "ready",
          error: "",
        } : item
      ));
      setImage(uploaded);
      setPreview(null);
      setPreviewSettingsKey("");
    } catch (error) {
      setPhotos((current) => current.map((item) =>
        item.id === id ? { ...item, status: "failed", error: messageOf(error) } : item
      ));
    } finally {
      batchBusyRef.current = false;
      setBatchBusy(false);
    }
  };

  const cancelJob = async () => {
    if (!api || !job?.canCancel || queueActionJobId !== null) return;
    setQueueActionJobId(job.id);
    try {
      setJob(await api.cancelPrintJob(job.id));
      setQueueJobs(await api.listPrintQueue());
    } catch (error) {
      setActionError(`Print job could not be cancelled. ${messageOf(error)}`);
    } finally {
      setQueueActionJobId(null);
    }
  };

  const refreshQueue = async () => {
    if (!api) return;
    setQueueRefreshing(true);
    try {
      setQueueJobs(await api.listPrintQueue());
    } catch (error) {
      setActionError(`Could not refresh the print queue. ${messageOf(error)}`);
    } finally {
      setQueueRefreshing(false);
    }
  };

  const controlQueueJob = async (jobId: string, action: "pause" | "resume" | "cancel") => {
    if (!api || queueActionJobId !== null) return;
    setQueueActionJobId(jobId);
    try {
      const updated = action === "pause"
        ? await api.pausePrintJob(jobId)
        : action === "resume"
          ? await api.resumePrintJob(jobId)
          : await api.cancelPrintJob(jobId);
      setQueueJobs((current) => current.map((item) => item.id === jobId ? updated : item));
      if (job?.id === jobId) setJob(updated);
      setActionError("");
    } catch (error) {
      const verb = action === "cancel" ? "cancelled" : `${action}d`;
      setActionError(`Print job could not be ${verb}. ${messageOf(error)}`);
    } finally {
      setQueueActionJobId(null);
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
  const previewPages = preview?.previewPages ?? [];
  const visiblePreviewPage = previewPages[previewPageIndex] ?? preview?.previewDataUrl;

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
        {connection !== "connected" ? (
          <form className="print-connection-form" onSubmit={startConnection}>
            <label>
              Print Agent API URL
              <input
                type="url"
                name="print-agent-url"
                autoComplete="url"
                placeholder="http://127.0.0.1:43123"
                value={apiBaseUrl}
                onChange={(event) => setApiBaseUrl(event.currentTarget.value)}
                disabled={connection === "connecting"}
                required
              />
            </label>
            <label>
              Connection token
              <input
                type="password"
                name="print-agent-token"
                autoComplete="off"
                value={connectionToken}
                onChange={(event) => setConnectionToken(event.currentTarget.value)}
                disabled={connection === "connecting"}
                required
              />
            </label>
            <button
              type="submit"
              className="primary print-connection-action"
              disabled={connection === "connecting"}
            >
              {connection === "connecting" ? "Connecting…" : connection === "error" ? "Retry connection" : "Connect"}
            </button>
          </form>
        ) : (
          <button
            type="button"
            className="secondary print-connection-action"
            onClick={disconnect}
            disabled={batchBusy}
          >
            Disconnect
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
            <input
              ref={photoFileRef}
              type="file"
              className="input-hidden"
              aria-label="Choose photos"
              accept=".jpg,.jpeg,.png,.tif,.tiff,image/jpeg,image/png,image/tiff"
              multiple
              tabIndex={-1}
              disabled={disconnected || batchBusy}
              onChange={(event) => {
                const selected = event.currentTarget.files;
                if (selected) void choosePhotos(selected);
                event.currentTarget.value = "";
              }}
            />
            <button
              type="button"
              className="secondary small-button"
              onClick={() => photoFileRef.current?.click()}
              disabled={disconnected || batchBusy}
            >
              <Upload size={15} aria-hidden />
              Choose photos
            </button>
          </div>
          {photos.length > 0 && (
            <section className="print-batch" aria-label="Selected photos">
              <h3>{outputMode === "single" ? "Photos · one per page" : "Photos · N-up sheet"}</h3>
              <label className="print-field">
                <span>Output layout</span>
                <select
                  aria-label="Output layout"
                  value={outputMode}
                  disabled={batchBusy}
                  onChange={(event) => {
                    setOutputMode(event.target.value as "single" | "n-up");
                    setPreview(null);
                    setPreviewSettingsKey("");
                  }}
                >
                  <option value="single">One photo per page</option>
                  <option value="n-up">Multiple photos per page (N-up)</option>
                </select>
              </label>
              {outputMode === "n-up" && (
                <>
                  <div className="print-field-pair">
                    <label className="print-field">
                      <span>Photo size on sheet</span>
                      <select
                        aria-label="Photo size on sheet"
                        value={photoSizeId}
                        disabled={batchBusy}
                        onChange={(event) => setPhotoSizeId(event.target.value)}
                      >
                        <option value="">Choose a photo size</option>
                        {photoSizes.map((size) => (
                          <option key={size.id} value={size.id}>{size.label}</option>
                        ))}
                      </select>
                    </label>
                    <label className="print-field">
                      <span>Photos per page</span>
                      <input
                        aria-label="Photos per page"
                        type="number"
                        min="1"
                        step="1"
                        placeholder="As many as fit"
                        value={photosPerPage}
                        disabled={batchBusy}
                        onChange={(event) => setPhotosPerPage(event.target.value)}
                      />
                    </label>
                  </div>
                  {!photoSizeId && (
                    <p className="print-muted-copy" role="status">
                      Choose one of the five existing photo sizes to preview and print this sheet.
                    </p>
                  )}
                  <p className="print-muted-copy">
                    Auto orientation, centred fill; 4 × 6 uses edge-to-edge and other papers use cut-marks with 3 mm margins and gaps. Counts clamp to page capacity; extra photos continue on later pages.
                  </p>
                </>
              )}
              <ol>
                {photos.map((photo, index) => (
                  <li key={photo.id}>
                    <button
                      type="button"
                      className="print-batch-photo"
                      onClick={() => photo.image && setImage(photo.image)}
                      disabled={!photo.image || batchBusy}
                    >
                      {index + 1}. {photo.file.name}
                    </button>
                    <span className={`print-batch-status is-${photo.status}`} role="status">
                      {photo.status}
                    </span>
                    {photo.error && <p className="print-error">{photo.error}</p>}
                    <div className="print-batch-actions">
                      <button
                        type="button"
                        className="secondary small-button"
                        aria-label={`Move ${photo.file.name} up`}
                        onClick={() => movePhoto(photo.id, -1)}
                        disabled={batchBusy || index === 0}
                      >
                        Move up
                      </button>
                      <button
                        type="button"
                        className="secondary small-button"
                        aria-label={`Move ${photo.file.name} down`}
                        onClick={() => movePhoto(photo.id, 1)}
                        disabled={batchBusy || index === photos.length - 1}
                      >
                        Move down
                      </button>
                      {photo.status === "failed" && outputMode === "single" && (
                        <button
                          type="button"
                          className="secondary small-button"
                          onClick={() => void retryPhoto(photo.id)}
                          disabled={batchBusy}
                        >
                          Retry {photo.file.name}
                        </button>
                      )}
                      <button
                        type="button"
                        className="secondary small-button"
                        aria-label={`Remove ${photo.file.name}`}
                        onClick={() => removePhoto(photo.id)}
                        disabled={batchBusy}
                      >
                        Remove
                      </button>
                    </div>
                  </li>
                ))}
              </ol>
              {uploadPaused && photos.some((photo) => photo.status === "pending") && (
                <div className="print-batch-choice" role="group" aria-label="After upload failure">
                  <p role="status">A photo could not be uploaded. Choose what to do with the remaining photos.</p>
                  <button
                    type="button"
                    className="secondary small-button"
                    onClick={() => void uploadPhotos(photos.filter((photo) => photo.status === "pending"))}
                    disabled={batchBusy}
                  >
                    Continue uploads
                  </button>
                  <button
                    type="button"
                    className="secondary small-button"
                    onClick={() => setUploadPaused(false)}
                    disabled={batchBusy}
                  >
                    Stop remaining uploads
                  </button>
                </div>
              )}
              {batchPaused && outputMode === "n-up" && photos.some((photo) => photo.image) && (
                <div className="print-batch-choice" role="group" aria-label="After print failure">
                  <p role="status">
                    {photos.some((photo) => photo.status === "unknown")
                      ? "The N-up print status is unknown. Check the print queue before retrying."
                      : "The N-up sheet failed. Retry the same ordered sheet or stop."}
                  </p>
                  {!photos.some((photo) => photo.status === "unknown") && (
                    <button type="button" className="secondary small-button" onClick={() => void runSheet()}>
                      Retry N-up sheet
                    </button>
                  )}
                  <button type="button" className="secondary small-button" onClick={() => setBatchPaused(false)}>
                    Stop remaining photos
                  </button>
                </div>
              )}
              {batchPaused && outputMode === "single" && photos.some((photo) => photo.status === "ready") && (
                <div className="print-batch-choice" role="group" aria-label="After print failure">
                  <p role="status">
                    {photos.some((photo) => photo.status === "unknown")
                      ? "A photo's print status is unknown. Check the print queue before retrying it."
                      : "A photo failed. Choose what to do with the remaining photos."}
                  </p>
                  <button
                    type="button"
                    className="secondary small-button"
                    onClick={() => void runBatch(photos.filter((photo) => photo.status === "ready").map((photo) => photo.id))}
                  >
                    Continue remaining photos
                  </button>
                  <button
                    type="button"
                    className="secondary small-button"
                    onClick={() => setBatchPaused(false)}
                  >
                    Stop remaining photos
                  </button>
                </div>
              )}
            </section>
          )}
          {activePhoto?.image && activeCrop && (
            <section className="print-crop-controls" aria-label={`Crop controls for ${activePhoto.file.name}`}>
              <h3>Crop · {activePhoto.file.name}</h3>
              <p>
                Oriented source pixels: x {activeCrop.x.toFixed(1)}, y {activeCrop.y.toFixed(1)},
                {" "}width {activeCrop.width.toFixed(1)}, height {activeCrop.height.toFixed(1)}
              </p>
              <label className="print-field">
                <span>Crop aspect ratio</span>
                <select
                  aria-label="Crop aspect ratio"
                  value={activePhoto.cropRatioMode}
                  onChange={(event) => setCropRatioMode(event.target.value as CropRatioMode)}
                  disabled={batchBusy}
                >
                  <option value="original">Original</option>
                  <option value="1:1">1:1</option>
                  <option value="3:2">3:2</option>
                  <option value="4:3">4:3</option>
                  <option value="5:7">5:7</option>
                  <option value="custom">Custom</option>
                </select>
              </label>
              {activePhoto.cropRatioMode === "custom" && (
                <label className="print-field">
                  <span>Custom width-to-height ratio</span>
                  <input
                    type="number"
                    min="0"
                    step="any"
                    value={activePhoto.customRatio}
                    onChange={(event) => setCustomCropRatio(event.target.value)}
                    aria-label="Custom ratio"
                    disabled={batchBusy}
                  />
                </label>
              )}
              {activeCropAspectRatio === null && activePhoto.cropRatioMode === "custom" && (
                <p className="print-warning" role="alert">Enter a positive custom crop ratio.</p>
              )}
              <div role="group" aria-label="Move crop">
                <button type="button" className="secondary small-button" onClick={() => moveCrop(0, -20)} disabled={batchBusy}>Move crop up</button>
                <button type="button" className="secondary small-button" onClick={() => moveCrop(-20, 0)} disabled={batchBusy}>Move crop left</button>
                <button type="button" className="secondary small-button" onClick={() => moveCrop(20, 0)} disabled={batchBusy}>Move crop right</button>
                <button type="button" className="secondary small-button" onClick={() => moveCrop(0, 20)} disabled={batchBusy}>Move crop down</button>
              </div>
              <div role="group" aria-label="Resize crop">
                <button type="button" className="secondary small-button" onClick={() => resizeCrop(0.9)} disabled={batchBusy}>Crop in</button>
                <button type="button" className="secondary small-button" onClick={() => resizeCrop(1.1)} disabled={batchBusy}>Crop out</button>
              </div>
            </section>
          )}
          <div className={`print-paper-stage${softProof ? " is-soft-proof" : ""}`}>
          <div
            className={`print-paper${settings?.borderless ? " is-borderless" : ""}`}
            style={{
              aspectRatio: preview?.layout
                ? `${preview.layout.widthMm} / ${preview.layout.heightMm}`
                : settings
                  ? (
                    paperOrientation(settings, activePhoto?.image ?? null, activeCrop) === "landscape"
                      ? `${Math.max(settings.widthMm, settings.heightMm)} / ${Math.min(settings.widthMm, settings.heightMm)}`
                      : `${Math.min(settings.widthMm, settings.heightMm)} / ${Math.max(settings.widthMm, settings.heightMm)}`
                  )
                  : "4 / 6",
            }}
          >
              {preview?.previewDataUrl && image ? (
                <img
                  src={visiblePreviewPage}
                  alt={outputMode === "n-up" ? `N-up print preview, page ${previewPageIndex + 1}` : "Print preview of the selected photo"}
                />
              ) : (
                <div className="print-preview-placeholder">
                  <span>{image ? "Preparing preview…" : "Your paper preview will appear here"}</span>
                </div>
              )}
            </div>
            {outputMode === "n-up" && previewPages.length > 1 && (
              <nav className="print-preview-pages" aria-label="N-up preview pages">
                <button
                  type="button"
                  className="secondary small-button"
                  onClick={() => setPreviewPageIndex((index) => Math.max(0, index - 1))}
                  disabled={previewPageIndex === 0}
                >
                  Previous page
                </button>
                <span>Page {previewPageIndex + 1} of {previewPages.length}</span>
                <button
                  type="button"
                  className="secondary small-button"
                  onClick={() => setPreviewPageIndex((index) => Math.min(previewPages.length - 1, index + 1))}
                  disabled={previewPageIndex >= previewPages.length - 1}
                >
                  Next page
                </button>
              </nav>
            )}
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
          {settings?.borderless && selectedBorderlessOption && (
            <p className="print-borderless-preview" role="status">
              Image extends {selectedBorderlessOption.amountMm} mm past each paper edge;
              {" "}the preview shows edge content cropped at the paper boundary.
            </p>
          )}
          {settings && (
            <p className="print-muted-copy" role="note" aria-label="Preview copy count">
              {settings.copies ?? 1} {(settings.copies ?? 1) === 1 ? "copy" : "copies"}
            </p>
          )}
          {preview?.gamutWarnings.length ? (
            <ul className="print-warning-list" aria-label="Out-of-gamut warnings">
              {preview.gamutWarnings.map((warning) => <li key={warning}>{warning}</li>)}
            </ul>
          ) : null}
          {preview && (
            <p className="print-muted-copy" role="status" aria-label="Printer hard margins">
              {preview.hardMarginsMm
                ? `Printer hard margins: top ${preview.hardMarginsMm.topMm.toFixed(1)} mm, right ${preview.hardMarginsMm.rightMm.toFixed(1)} mm, bottom ${preview.hardMarginsMm.bottomMm.toFixed(1)} mm, left ${preview.hardMarginsMm.leftMm.toFixed(1)} mm.`
                : "Printer hard margins are unknown."}
            </p>
          )}
          {outputMode === "n-up" && preview?.layout && (
            <p className="print-muted-copy" role="status">
              {preview.layout.orientation} · {preview.layout.photosPerPage} per page ·
              {" "}{preview.layout.capacity} capacity · {preview.layout.pageCount} page(s) ·
              {" "}{preview.layout.style}
              {preview.layout.marginMm > 0 ? ` · ${preview.layout.marginMm} mm margins/gaps` : ""}
            </p>
          )}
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
                    if (selected) updateSettings(selected.settings);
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
                  disabled={!capabilitiesMatchSettings}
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

            <label className="print-field">
              <span>Paper orientation</span>
              <select
                value={settings ? selectedOrientationMode(settings) : "portrait"}
                disabled={!settings}
                onChange={(event) => {
                  if (
                    event.target.value === "auto" ||
                    event.target.value === "portrait" ||
                    event.target.value === "landscape"
                  ) {
                    updateOrientation(event.target.value);
                  }
                }}
                aria-label="Paper orientation"
              >
                <option value="auto">Auto</option>
                <option value="portrait">Portrait</option>
                <option value="landscape">Landscape</option>
              </select>
            </label>

            <label className="print-field">
              <span>Copies</span>
              <input
                type="number"
                min="1"
                max="99"
                step="1"
                value={settings?.copies ?? 1}
                onChange={(event) => updateSettings({ copies: Number(event.target.value) })}
                aria-label="Copies"
              />
            </label>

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

            <fieldset className="print-margin-fields">
              <legend>Margins (mm)</legend>
              <label className="print-check-control">
                <input
                  type="checkbox"
                  checked={marginsLinked}
                  onChange={(event) => linkPageMargins(event.target.checked)}
                  aria-label="Link all margins"
                />
                Link all margins
              </label>
              <div className="print-field-pair">
                {([
                  ["topMm", "Top margin (mm)"],
                  ["rightMm", "Right margin (mm)"],
                  ["bottomMm", "Bottom margin (mm)"],
                  ["leftMm", "Left margin (mm)"],
                ] as const).map(([side, label]) => (
                  <label className="print-field" key={side}>
                    <span>{label}</span>
                    <input
                      type="number"
                      min="0"
                      step="0.1"
                      value={settings?.margins?.[side] ?? 0}
                      onChange={(event) => updateMargin(side, Number(event.target.value))}
                      aria-label={label}
                    />
                  </label>
                ))}
              </div>
              {outputMode === "n-up" && (
                <p className="print-muted-copy">
                  Margins are added outside the sheet layout&apos;s existing spacing.
                </p>
              )}
            </fieldset>

            <div className="print-field-pair">
              <label className="print-field">
                <span>Media type</span>
                <select
                  value={settings?.mediaTypeId ?? ""}
                  onChange={(event) => updateSettings({ mediaTypeId: event.target.value })}
                  aria-label="Media type"
                  disabled={!capabilitiesMatchSettings}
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
                  disabled={!capabilitiesMatchSettings}
                >
                  {capabilities?.qualityLevels.map((option) => (
                    <option key={option.id} value={option.id}>
                      {option.semanticLabel ?? option.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <label className="print-check-control">
              <input
                type="checkbox"
                checked={settings?.borderless ?? false}
                disabled={!currentBorderlessSupported}
                onChange={(event) => {
                  if (!event.target.checked) {
                    updateSettings({
                      borderless: false,
                      borderlessExpansionId: null,
                      borderlessExpansionMm: null,
                    });
                    return;
                  }
                  const defaultOption = borderlessOptions.find(
                    (option) => option.id === capabilities?.defaultBorderlessExpansionId,
                  );
                  updateSettings({
                    borderless: true,
                    borderlessExpansionId: defaultOption?.id ?? null,
                    borderlessExpansionMm: defaultOption?.amountMm ?? null,
                  });
                }}
                aria-label="Borderless"
              />
              Borderless
            </label>
            {!currentBorderlessSupported && (
              <p className="print-muted-copy">
                Borderless printing is unavailable for the selected paper and media; the driver default remains in effect.
              </p>
            )}
            {currentHighSpeed ? (
              <>
                <label className="print-check-control">
                  <input
                    type="checkbox"
                    checked={
                      typeof settings?.highSpeed === "boolean"
                        ? settings.highSpeed
                        : currentHighSpeed.defaultEnabled
                    }
                    disabled={!capabilitiesMatchSettings}
                    onChange={(event) => updateSettings({ highSpeed: event.target.checked })}
                    aria-label="High speed / bidirectional"
                  />
                  High speed / bidirectional
                </label>
                <p className="print-muted-copy">
                  Enabling it may increase speed while reducing output quality.
                </p>
              </>
            ) : capabilitiesMatchSettings ? (
              <p className="print-muted-copy">
                High speed / bidirectional is unavailable for the selected paper and media; the driver default remains in effect.
              </p>
            ) : (
              <p className="print-muted-copy">
                High speed / bidirectional is available only when reported by the selected printer and media.
              </p>
            )}
            {currentColorMode ? (
              <label className="print-field">
                <span>Color mode</span>
                <select
                  value={settings?.colorModeId ?? ""}
                  onChange={(event) =>
                    updateSettings({ colorModeId: event.target.value || null })
                  }
                  aria-label="Color mode"
                  disabled={!capabilitiesMatchSettings}
                >
                  <option value="">
                    {currentColorMode.defaultModeId
                      ? `Driver default (${currentColorMode.modes.find(
                          (mode) => mode.id === currentColorMode.defaultModeId,
                        )?.semanticLabel ?? "reported mode"})`
                      : "Driver default"}
                  </option>
                  {currentColorMode.modes.map((mode) => (
                    <option key={mode.id} value={mode.id}>
                      {mode.semanticLabel === "Black and white"
                        ? blackAndWhiteModeCount > 1
                          ? `Black and white (${mode.label})`
                          : "Black and white"
                        : mode.semanticLabel ?? mode.label}
                    </option>
                  ))}
                </select>
              </label>
            ) : capabilitiesMatchSettings ? (
              <p className="print-muted-copy">
                Color mode is unavailable unless the selected printer and media report both Color and Black and white; the driver default remains in effect.
              </p>
            ) : (
              <p className="print-muted-copy">
                Color mode is available only when both modes are reported by the selected printer and media.
              </p>
            )}
            {currentBorderlessSupported && (
              <label className="print-field">
                <span>Borderless expansion</span>
                <select
                  value={settings?.borderlessExpansionId ?? ""}
                  disabled={!settings?.borderless}
                  onChange={(event) => {
                    const option = borderlessOptions.find((candidate) => candidate.id === event.target.value);
                    updateSettings({
                      borderlessExpansionId: option?.id ?? null,
                      borderlessExpansionMm: option?.amountMm ?? null,
                    });
                  }}
                  aria-label="Borderless expansion"
                >
                  {!settings?.borderless && <option value="">Driver default</option>}
                  {borderlessOptions.map((option) => (
                    <option key={option.id} value={option.id}>
                      {option.label} · {option.amountMm} mm
                    </option>
                  ))}
                </select>
              </label>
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
                  disabled={!capabilitiesMatchSettings}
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
            <p
              className={
                warning.startsWith("Printer hard margins are unknown") ||
                warning.startsWith("Selected margins are smaller")
                  ? "print-warning"
                  : "print-muted-copy"
              }
              key={warning}
            >
              {warning}
            </p>
          ))}
          <button
            type="button"
            className="primary print-submit"
            onClick={() => outputMode === "n-up"
              ? void runSheet()
              : void runBatch(photos.filter((photo) => photo.status === "ready").map((photo) => photo.id))}
            disabled={!canPrint}
          >
            <Printer size={16} aria-hidden />
            {outputMode === "n-up" ? "Print N-up sheet" : "Print photos one per page"}
          </button>
          {!canPrint && (
            <p className="print-muted-copy">
              {!borderlessReady
                ? "Choose a driver-reported borderless expansion before printing."
                : !image
                ? "Choose a photo after connecting to enable printing."
                : previewPending || !currentPreview
                  ? "Wait for a current preview before printing."
                  : !readyCropRatiosValid
                    ? "Enter a positive crop aspect ratio for each ready photo."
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
                    : job.status === "unknown"
                      ? job.statusMessage ?? "The print queue has not confirmed this job's state."
                      : job.status === "paused"
                        ? "Print job paused."
                    : `Print job ${job.status}: ${job.progressPercent}%`}
              </p>
              {(job.status === "queued" || job.status === "printing") && (
                <progress value={job.progressPercent} max={100} aria-label={`Print progress ${job.progressPercent}%`} />
              )}
              {job.canCancel && (
                <button
                  type="button"
                  className="secondary small-button"
                  onClick={() => void cancelJob()}
                  disabled={queueActionJobId !== null}
                >
                  Cancel print job
                </button>
              )}
            </div>
          )}
          <div className="print-recent-jobs">
            <div className="print-queue-heading">
              <h3>PhotoMaster print queue</h3>
              <button
                type="button"
                className="secondary small-button"
                onClick={() => void refreshQueue()}
                disabled={!api || queueRefreshing || queueActionJobId !== null}
              >
                {queueRefreshing ? "Refreshing…" : "Refresh queue"}
              </button>
            </div>
            <p className="print-muted-copy">
              Cancelling a job cannot recall pages already sent to the printer.
            </p>
            {queueJobs.length === 0 ? (
              <p className="print-muted-copy">No print jobs have been submitted from this agent.</p>
            ) : (
              <ul>
                {queueJobs.map((queueJob) => (
                  <li key={queueJob.id}>
                    <strong>{queueJob.imageSummary ?? "Print job"}</strong>
                    {" · "}{queueJob.printerName ?? "Printer"}
                    {" · "}{queueJob.status}
                    {" · "}{queueJob.progressPercent}%
                    {queueJob.submittedAt && (
                      <> · <time dateTime={queueJob.submittedAt}>{new Date(queueJob.submittedAt).toLocaleString()}</time></>
                    )}
                    {queueJob.statusMessage && <p>{queueJob.statusMessage}</p>}
                    {queueActionJobId === queueJob.id && <p role="status">Updating print queue…</p>}
                    <div className="print-queue-actions">
                      {queueJob.canPause && (
                        <button
                          type="button"
                          className="secondary small-button"
                          onClick={() => void controlQueueJob(queueJob.id, "pause")}
                          disabled={queueActionJobId !== null}
                        >
                          Pause
                        </button>
                      )}
                      {queueJob.canResume && (
                        <button
                          type="button"
                          className="secondary small-button"
                          onClick={() => void controlQueueJob(queueJob.id, "resume")}
                          disabled={queueActionJobId !== null}
                        >
                          Resume
                        </button>
                      )}
                      {queueJob.canCancel && (
                        <button
                          type="button"
                          className="secondary small-button"
                          onClick={() => void controlQueueJob(queueJob.id, "cancel")}
                          disabled={queueActionJobId !== null}
                        >
                          Cancel
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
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
