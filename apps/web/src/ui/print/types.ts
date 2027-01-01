export type PrintOption = { id: string; label: string; semanticLabel?: string | null };
export type BorderlessExpansionOption = {
  id: string;
  label: string;
  amountMm: number | null;
};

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
export type PrintPhoto = {
  imageId: string;
  crop: CropRect | null;
  cropAspectRatio?: number | null;
};
export type SheetLayout = { photoSizeId: string; photosPerPage: number | null };
export type PhotoSize = { id: string; label: string; widthMm: number; heightMm: number };
export type PageMargins = {
  topMm: number;
  rightMm: number;
  bottomMm: number;
  leftMm: number;
};

export type PrintSettings = {
  printerName: string;
  paperSizeId: string;
  widthMm: number;
  heightMm: number;
  fitMode: "fit" | "fill" | "stretch";
  mediaTypeId: string;
  qualityId: string;
  borderless: boolean;
  borderlessExpansionId?: string | null;
  borderlessExpansionMm?: number | null;
  highSpeed?: boolean | null;
  colorModeId?: string | null;
  margins?: PageMargins;
  orientationMode?: "auto" | "portrait" | "landscape" | null;
  copies?: number;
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
  hardMarginsMm?: PageMargins | null;
  previewPages?: string[];
  layout?: {
    orientation: "portrait" | "landscape";
    style: "edge-to-edge" | "cut-marks";
    capacity: number;
    photosPerPage: number;
    photoCount: number;
    pageCount: number;
    widthMm: number;
    heightMm: number;
    marginMm: number;
    gapMm: number;
    userMarginsMm?: PageMargins;
    placements: {
      index: number;
      page: number;
      row: number;
      column: number;
      xMm: number;
      yMm: number;
      widthMm: number;
      heightMm: number;
    }[];
  } | null;
};

export type PrinterSummary = { name: string; isDefault: boolean };

export type PrinterCapabilities = {
  paperSizes: PrintOption[];
  mediaTypes: PrintOption[];
  qualityLevels: PrintOption[];
  supportsBorderless: boolean;
  borderlessPaperSizeId?: string | null;
  borderlessMediaTypeId?: string | null;
  borderlessExpansions?: BorderlessExpansionOption[];
  defaultBorderlessExpansionId?: string | null;
  borderlessDefault?: boolean;
  highSpeed?: HighSpeedCapability | null;
  colorMode?: ColorModeCapability | null;
  colorOwners: ("app" | "driver")[];
};
export type HighSpeedCapability = {
  enabledOptionId: string;
  disabledOptionId: string;
  defaultEnabled: boolean;
};
export type ColorModeCapability = {
  modes: PrintOption[];
  defaultModeId?: string | null;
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
  status: "queued" | "printing" | "paused" | "completed" | "failed" | "cancelled" | "unknown";
  progressPercent: number;
  canCancel: boolean;
  canPause?: boolean;
  canResume?: boolean;
  errorMessage?: string;
  printerName?: string;
  imageSummary?: string;
  createdAt?: string;
  submittedAt?: string;
  spoolerJobId?: number;
  statusMessage?: string;
};

export type PrintLogEntry = {
  timestamp: string;
  imageFileName: string;
  printerName: string;
  paperName: string;
  profileName: string | null;
  jobStatus: PrintJob["status"];
};
