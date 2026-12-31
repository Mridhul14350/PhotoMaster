export type PrintOption = { id: string; label: string; semanticLabel?: string | null };

export type ImageMetadata = {
  id: string;
  fileName: string;
  widthPx: number;
  heightPx: number;
  colorMode: string;
  bitDepth: number;
  embeddedProfileName: string | null;
};

export type CropRect = { x: number; y: number; width: number; height: number };

export type PrintSettings = {
  printerName: string;
  paperSizeId: string;
  widthMm: number;
  heightMm: number;
  fitMode: "fit" | "fill" | "stretch";
  mediaTypeId: string;
  qualityId: string;
  borderless: boolean;
  profileId: string | null;
  renderingIntent:
    | "perceptual"
    | "relative_colorimetric"
    | "saturation"
    | "absolute_colorimetric";
  colorOwner: "app" | "driver";
};

export type PreviewResult = {
  previewDataUrl: string;
  ppi: number;
  gamutWarnings: string[];
  warnings: string[];
  settingsRevision: string;
};

export type PrinterSummary = { name: string; isDefault: boolean };

export type PrinterCapabilities = {
  paperSizes: PrintOption[];
  mediaTypes: PrintOption[];
  qualityLevels: PrintOption[];
  supportsBorderless: boolean;
  colorOwners: ("app" | "driver")[];
};

export type Profile = {
  id: string;
  name: string;
  printerName: string | null;
  paperName: string | null;
};

export type PrintPreset = { id: string; name: string; settings: PrintSettings };

export type PrintJob = {
  id: string;
  status: "queued" | "printing" | "completed" | "failed" | "cancelled";
  progressPercent: number;
  canCancel: boolean;
  errorMessage?: string;
};

export type PrintLogEntry = {
  timestamp: string;
  imageFileName: string;
  printerName: string;
  paperName: string;
  profileName: string | null;
  jobStatus: PrintJob["status"];
};
