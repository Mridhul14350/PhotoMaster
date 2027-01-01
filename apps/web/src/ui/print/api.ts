import {
  normalizePrintAgentApiUrl,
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
  SheetLayout,
  PrinterCapabilities,
  ColorModeCapability,
  PrinterSummary,
  Profile,
} from "./types.js";

type JsonRecord = Record<string, unknown>;

export class PrintApiError extends Error {
  readonly status: number | null;
  readonly code: string | null;
  readonly recoverable = true;
  readonly responseBody: unknown;
  readonly warnings: string[];

  constructor(
    message: string,
    options: {
      status: number | null;
      code?: string | null;
      responseBody?: unknown;
      warnings?: string[];
      cause?: unknown;
    },
  ) {
    super(message, { cause: options.cause });
    this.name = "PrintApiError";
    this.status = options.status;
    this.code = options.code ?? null;
    this.responseBody = options.responseBody;
    this.warnings = options.warnings ?? [];
  }
}

export interface PrintApi {
  uploadImage(file: File): Promise<ImageMetadata>;
  getImageMetadata(imageId: string): Promise<ImageMetadata>;
  renderPreview(
    imageId: string,
    settings: PrintSettings,
    softProof: boolean,
    crop?: CropRect,
    cropAspectRatio?: number,
  ): Promise<PreviewResult>;
  listPhotoSizes(): Promise<PhotoSize[]>;
  renderSheetPreview(
    imageId: string,
    settings: PrintSettings,
    softProof: boolean,
    photos: PrintPhoto[],
    sheet: SheetLayout,
  ): Promise<PreviewResult>;
  listPrinters(): Promise<PrinterSummary[]>;
  getPrinterCapabilities(
    printerName: string,
    paperSizeId: string,
    mediaTypeId: string,
  ): Promise<PrinterCapabilities>;
  getPrinterSettings(printerName: string): Promise<PrintSettings>;
  savePrinterSettings(printerName: string, settings: PrintSettings): Promise<void>;
  listProfiles(): Promise<Profile[]>;
  importProfile(file: File): Promise<Profile>;
  createPrintJob(
    imageId: string,
    settings: PrintSettings,
    crop?: CropRect,
    cropAspectRatio?: number,
  ): Promise<PrintJob>;
  createSheetPrintJob(
    settings: PrintSettings,
    photos: PrintPhoto[],
    sheet: SheetLayout,
  ): Promise<PrintJob>;
  getPrintJob(jobId: string): Promise<PrintJob>;
  listPrintQueue(): Promise<PrintJob[]>;
  cancelPrintJob(jobId: string): Promise<PrintJob>;
  pausePrintJob(jobId: string): Promise<PrintJob>;
  resumePrintJob(jobId: string): Promise<PrintJob>;
  listPresets(): Promise<PrintPreset[]>;
  listPrintLogs(): Promise<PrintLogEntry[]>;
}

function isRecord(value: unknown): value is JsonRecord {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isString(value: unknown): value is string {
  return typeof value === "string";
}

function isNullableString(value: unknown): value is string | null {
  return value === null || isString(value);
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(isString);
}

function isPageMargins(value: unknown): boolean {
  return isRecord(value) &&
    ["topMm", "rightMm", "bottomMm", "leftMm"].every((side) =>
      isFiniteNumber(value[side]) && value[side] >= 0
    );
}

function isSheetPreviewLayout(value: unknown): boolean {
  return value === null || value === undefined || (
    isRecord(value) &&
    (value.orientation === "portrait" || value.orientation === "landscape") &&
    (value.style === "edge-to-edge" || value.style === "cut-marks") &&
    (value.fill === "centred" || value.fill === "corner") &&
    isFiniteNumber(value.capacity) &&
    isFiniteNumber(value.photosPerPage) &&
    isFiniteNumber(value.photoCount) &&
    isFiniteNumber(value.pageCount) &&
    isFiniteNumber(value.widthMm) &&
    isFiniteNumber(value.heightMm) &&
    isFiniteNumber(value.marginMm) &&
    isFiniteNumber(value.gapMm) &&
    (value.userMarginsMm === undefined || isPageMargins(value.userMarginsMm)) &&
    Array.isArray(value.placements) &&
    value.placements.every((item) =>
      isRecord(item) &&
      isFiniteNumber(item.index) &&
      isFiniteNumber(item.page) &&
      isFiniteNumber(item.row) &&
      isFiniteNumber(item.column) &&
      isFiniteNumber(item.xMm) &&
      isFiniteNumber(item.yMm) &&
      isFiniteNumber(item.widthMm) &&
      isFiniteNumber(item.heightMm)
    )
  );
}

function isPrintOption(value: unknown): boolean {
  return isRecord(value) &&
    isString(value.id) &&
    isString(value.label) &&
    (value.semanticLabel === undefined || isNullableString(value.semanticLabel));
}

function isImageMetadata(value: unknown): value is ImageMetadata {
  return isRecord(value) &&
    isString(value.id) &&
    isString(value.fileName) &&
    isFiniteNumber(value.widthPx) &&
    isFiniteNumber(value.heightPx) &&
    isString(value.colorMode) &&
    isFiniteNumber(value.bitDepth) &&
    isNullableString(value.embeddedProfileName);
}

function isPrintSettings(value: unknown): value is PrintSettings {
  return isRecord(value) &&
    isString(value.printerName) &&
    isString(value.paperSizeId) &&
    isFiniteNumber(value.widthMm) &&
    isFiniteNumber(value.heightMm) &&
    (value.fitMode === "fit" || value.fitMode === "fill" || value.fitMode === "stretch") &&
    isString(value.mediaTypeId) &&
    isString(value.qualityId) &&
    typeof value.borderless === "boolean" &&
    isNullableString(value.profileId) &&
    (
      value.renderingIntent === "perceptual" ||
      value.renderingIntent === "relative_colorimetric" ||
      value.renderingIntent === "saturation" ||
      value.renderingIntent === "absolute_colorimetric"
    ) &&
    (value.colorOwner === "app" || value.colorOwner === "driver") &&
    (
      value.orientationMode === undefined ||
      value.orientationMode === null ||
      value.orientationMode === "auto" ||
      value.orientationMode === "portrait" ||
      value.orientationMode === "landscape"
    ) &&
    (
      value.colorModeId === undefined ||
      value.colorModeId === null ||
      (isString(value.colorModeId) && value.colorModeId.length > 0)
    ) &&
    (value.margins === undefined || isPageMargins(value.margins));
}

function isColorModeCapability(value: unknown): value is ColorModeCapability {
  return isRecord(value) &&
    Array.isArray(value.modes) &&
    value.modes.every(isPrintOption) &&
    (
      value.defaultModeId === undefined ||
      value.defaultModeId === null ||
      (
        isString(value.defaultModeId) &&
        value.modes.some((mode) => isRecord(mode) && mode.id === value.defaultModeId)
      )
    );
}

function isPreviewResult(value: unknown): value is PreviewResult {
  return isRecord(value) &&
    isString(value.previewDataUrl) &&
    isFiniteNumber(value.ppi) &&
    isStringArray(value.gamutWarnings) &&
    isStringArray(value.warnings) &&
    isString(value.settingsRevision) &&
    (
      value.hardMarginsMm === undefined ||
      value.hardMarginsMm === null ||
      isPageMargins(value.hardMarginsMm)
    ) &&
    (value.previewPages === undefined || isStringArray(value.previewPages)) &&
    isSheetPreviewLayout(value.layout);
}

function isPhotoSize(value: unknown): value is PhotoSize {
  return isRecord(value) &&
    isString(value.id) &&
    isString(value.label) &&
    isFiniteNumber(value.widthMm) &&
    isFiniteNumber(value.heightMm);
}

function isPrinterSummary(value: unknown): value is PrinterSummary {
  return isRecord(value) && isString(value.name) && typeof value.isDefault === "boolean";
}

function isPrinterCapabilities(value: unknown): value is PrinterCapabilities {
  return isRecord(value) &&
    Array.isArray(value.paperSizes) && value.paperSizes.every(isPrintOption) &&
    Array.isArray(value.mediaTypes) && value.mediaTypes.every(isPrintOption) &&
    Array.isArray(value.qualityLevels) && value.qualityLevels.every(isPrintOption) &&
    typeof value.supportsBorderless === "boolean" &&
    Array.isArray(value.colorOwners) &&
    value.colorOwners.every((owner) => owner === "app" || owner === "driver") &&
    (
      value.colorMode === undefined ||
      value.colorMode === null ||
      isColorModeCapability(value.colorMode)
    );
}

function isProfile(value: unknown): value is Profile {
  return isRecord(value) &&
    isString(value.id) &&
    isString(value.name) &&
    isNullableString(value.printerName) &&
    isNullableString(value.paperName);
}

function isPrintJob(value: unknown): value is PrintJob {
  return isRecord(value) &&
    isString(value.id) &&
    (
      value.status === "queued" ||
      value.status === "printing" ||
      value.status === "paused" ||
      value.status === "completed" ||
      value.status === "failed" ||
      value.status === "cancelled" ||
      value.status === "unknown"
    ) &&
    isFiniteNumber(value.progressPercent) &&
    typeof value.canCancel === "boolean" &&
    (value.canPause === undefined || typeof value.canPause === "boolean") &&
    (value.canResume === undefined || typeof value.canResume === "boolean") &&
    (value.errorMessage === undefined || isString(value.errorMessage)) &&
    (value.printerName === undefined || isString(value.printerName)) &&
    (value.imageSummary === undefined || isString(value.imageSummary)) &&
    (value.createdAt === undefined || isString(value.createdAt)) &&
    (value.submittedAt === undefined || isString(value.submittedAt)) &&
    (value.spoolerJobId === undefined || isFiniteNumber(value.spoolerJobId)) &&
    (value.statusMessage === undefined || isString(value.statusMessage));
}

function isPrintPreset(value: unknown): value is PrintPreset {
  return isRecord(value) &&
    isString(value.id) &&
    isString(value.name) &&
    isPrintSettings(value.settings);
}

function isPrintLogEntry(value: unknown): value is PrintLogEntry {
  return isRecord(value) &&
    isString(value.timestamp) &&
    isString(value.imageFileName) &&
    isString(value.printerName) &&
    isString(value.paperName) &&
    isNullableString(value.profileName) &&
    (
      value.jobStatus === "queued" ||
      value.jobStatus === "printing" ||
      value.jobStatus === "completed" ||
      value.jobStatus === "failed" ||
      value.jobStatus === "cancelled" ||
      value.jobStatus === "unknown"
    );
}

function isArrayOf<T>(value: unknown, isItem: (entry: unknown) => entry is T): value is T[] {
  return Array.isArray(value) && value.every(isItem);
}

function requiredSegment(value: string, description: string): string {
  if (!value || encodeURIComponent(value) === "." || encodeURIComponent(value) === "..") {
    throw new TypeError(`${description} must be a non-empty path segment`);
  }
  return encodeURIComponent(value);
}

function getApiBaseUrl(connection: PrintAgentConnection): string {
  if (
    !connection ||
    typeof connection.connectionToken !== "string" ||
    connection.connectionToken.length === 0
  ) {
    throw new TypeError("Print Agent connection requires an API URL and connection token");
  }
  return normalizePrintAgentApiUrl(connection.apiBaseUrl);
}

function readErrorDetails(body: unknown): {
  code: string | null;
  message: string | null;
  warnings: string[];
} {
  const error = isRecord(body) && isRecord(body.error) ? body.error : body;
  if (!isRecord(error)) return { code: null, message: null, warnings: [] };
  const warnings = isStringArray(error.warnings)
    ? error.warnings
    : isRecord(body) && isStringArray(body.warnings)
      ? body.warnings
      : [];
  return {
    code: isString(error.code) ? error.code : null,
    message: isString(error.message) ? error.message : null,
    warnings,
  };
}

async function readResponseBody(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return undefined;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return text;
  }
}

export function createPrintApi(
  connection: PrintAgentConnection,
  fetchImpl: typeof fetch = fetch,
): PrintApi {
  const apiBaseUrl = getApiBaseUrl(connection);

  async function request(path: string, init: RequestInit = {}): Promise<Response> {
    const headers = new Headers(init.headers);
    headers.set("Authorization", `Bearer ${connection.connectionToken}`);
    if (init.body && typeof init.body === "string") {
      headers.set("Content-Type", "application/json");
    }

    let response: Response;
    try {
      response = await fetchImpl(`${apiBaseUrl}${path}`, {
        ...init,
        headers,
        credentials: "omit",
        cache: "no-store",
        redirect: "error",
      });
    } catch (cause) {
      if (cause instanceof Error && cause.name === "AbortError") throw cause;
      throw new PrintApiError("The local Print Agent could not be reached.", {
        status: null,
        code: "LOCAL_API_UNAVAILABLE",
        cause,
      });
    }

    if (!response.ok) {
      const responseBody = await readResponseBody(response);
      const details = readErrorDetails(responseBody);
      throw new PrintApiError(
        details.message ?? `The local Print Agent returned HTTP ${response.status}.`,
        {
          status: response.status,
          code: details.code,
          responseBody,
          warnings: details.warnings,
        },
      );
    }
    return response;
  }

  async function json<T>(
    path: string,
    init: RequestInit,
    isExpected: (value: unknown) => value is T,
  ): Promise<T> {
    const response = await request(path, init);
    let body: unknown;
    try {
      body = await response.json() as unknown;
    } catch (cause) {
      throw new PrintApiError("The local Print Agent returned an invalid JSON response.", {
        status: response.status,
        code: "INVALID_API_RESPONSE",
        cause,
      });
    }
    if (!isExpected(body)) {
      throw new PrintApiError("The local Print Agent returned an invalid API response.", {
        status: response.status,
        code: "INVALID_API_RESPONSE",
        responseBody: body,
      });
    }
    return body;
  }

  async function jsonArray<T>(
    path: string,
    isItem: (value: unknown) => value is T,
  ): Promise<T[]> {
    return json(path, { method: "GET" }, (value): value is T[] => isArrayOf(value, isItem));
  }

  async function getImageMetadata(imageId: string): Promise<ImageMetadata> {
    return json(
      `/api/images/${requiredSegment(imageId, "Image ID")}`,
      { method: "GET" },
      isImageMetadata,
    );
  }

  return {
    async uploadImage(file) {
      const uploaded = await json(
        "/api/images",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/octet-stream",
            "X-Photo-Filename": encodeURIComponent(file.name),
          },
          body: file,
        },
        (value): value is { id: string } =>
          isRecord(value) && isString(value.id) && value.id.length > 0,
      );
      return getImageMetadata(uploaded.id);
    },
    getImageMetadata,
    renderPreview(imageId, settings, softProof, crop, cropAspectRatio) {
      return json(
        `/api/images/${requiredSegment(imageId, "Image ID")}/preview`,
        {
          method: "POST",
          body: JSON.stringify({
            settings,
            softProof,
            ...(crop ? { crop } : {}),
            ...(cropAspectRatio === undefined ? {} : { cropAspectRatio }),
          }),
        },
        isPreviewResult,
      );
    },
    listPhotoSizes() {
      return jsonArray("/api/photo-sizes", isPhotoSize);
    },
    renderSheetPreview(imageId, settings, softProof, photos, sheet) {
      return json(
        `/api/images/${requiredSegment(imageId, "Image ID")}/preview`,
        { method: "POST", body: JSON.stringify({ settings, softProof, photos, sheet }) },
        isPreviewResult,
      );
    },
    listPrinters() {
      return jsonArray("/api/printers", isPrinterSummary);
    },
    getPrinterCapabilities(printerName, paperSizeId, mediaTypeId) {
      const context = new URLSearchParams({ paperSizeId, mediaTypeId });
      return json(
        `/api/printers/${requiredSegment(printerName, "Printer name")}/capabilities?${context}`,
        { method: "GET" },
        isPrinterCapabilities,
      );
    },
    getPrinterSettings(printerName) {
      return json(
        `/api/printers/${requiredSegment(printerName, "Printer name")}/settings`,
        { method: "GET" },
        isPrintSettings,
      );
    },
    async savePrinterSettings(printerName, printSettings) {
      const response = await request(
        `/api/printers/${requiredSegment(printerName, "Printer name")}/settings`,
        { method: "PUT", body: JSON.stringify(printSettings) },
      );
      if (response.status !== 204) {
        const responseBody = await readResponseBody(response);
        throw new PrintApiError("The local Print Agent returned an invalid settings response.", {
          status: response.status,
          code: "INVALID_API_RESPONSE",
          responseBody,
        });
      }
    },
    listProfiles() {
      return jsonArray("/api/profiles", isProfile);
    },
    importProfile(file) {
      const body = new FormData();
      body.set("file", file);
      return json("/api/profiles", { method: "POST", body }, isProfile);
    },
    createPrintJob(imageId, printSettings, crop, cropAspectRatio) {
      return json(
        "/api/print/jobs",
        {
          method: "POST",
          body: JSON.stringify({
            imageId,
            settings: printSettings,
            ...(crop ? { crop } : {}),
            ...(cropAspectRatio === undefined ? {} : { cropAspectRatio }),
          }),
        },
        isPrintJob,
      );
    },
    createSheetPrintJob(printSettings, photos, sheet) {
      return json(
        "/api/print/jobs",
        { method: "POST", body: JSON.stringify({ settings: printSettings, photos, sheet }) },
        isPrintJob,
      );
    },
    getPrintJob(jobId) {
      return json(
        `/api/print/jobs/${requiredSegment(jobId, "Print job ID")}`,
        { method: "GET" },
        isPrintJob,
      );
    },
    listPrintQueue() {
      return jsonArray("/api/print/queue", isPrintJob);
    },
    cancelPrintJob(jobId) {
      return json(
        `/api/print/jobs/${requiredSegment(jobId, "Print job ID")}/cancel`,
        { method: "POST" },
        isPrintJob,
      );
    },
    pausePrintJob(jobId) {
      return json(
        `/api/print/jobs/${requiredSegment(jobId, "Print job ID")}/pause`,
        { method: "POST" },
        isPrintJob,
      );
    },
    resumePrintJob(jobId) {
      return json(
        `/api/print/jobs/${requiredSegment(jobId, "Print job ID")}/resume`,
        { method: "POST" },
        isPrintJob,
      );
    },
    listPresets() {
      return jsonArray("/api/presets", isPrintPreset);
    },
    listPrintLogs() {
      return jsonArray("/api/logs/prints", isPrintLogEntry);
    },
  };
}
