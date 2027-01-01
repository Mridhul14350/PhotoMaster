"""Shared, JSON-serializable API contracts for the local print agent."""

from dataclasses import dataclass, field, fields
from datetime import datetime
from enum import Enum
from typing import Any


class FitMode(str, Enum):
    FIT = "fit"
    FILL = "fill"
    STRETCH = "stretch"


class RenderingIntent(str, Enum):
    PERCEPTUAL = "perceptual"
    RELATIVE_COLORIMETRIC = "relative_colorimetric"
    SATURATION = "saturation"
    ABSOLUTE_COLORIMETRIC = "absolute_colorimetric"


class ColorOwner(str, Enum):
    APP = "app"
    DRIVER = "driver"


class OrientationMode(str, Enum):
    AUTO = "auto"
    PORTRAIT = "portrait"
    LANDSCAPE = "landscape"


class PrintJobStatus(str, Enum):
    QUEUED = "queued"
    PRINTING = "printing"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


def _camel_case(name: str) -> str:
    first, *rest = name.split("_")
    return first + "".join(part.capitalize() for part in rest)


def _serialize(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, JsonModel):
        return value.to_dict()
    if isinstance(value, (list, tuple)):
        return [_serialize(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    return value


def is_valid_copy_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 99


class JsonModel:
    def to_dict(self) -> dict[str, Any]:
        return {
            _camel_case(field.name): _serialize(getattr(self, field.name))
            for field in fields(self)
        }


@dataclass
class ImageMetadata(JsonModel):
    id: str
    file_name: str
    width_px: int
    height_px: int
    color_mode: str
    bit_depth: int
    embedded_profile_name: str | None


@dataclass(frozen=True)
class CropRect(JsonModel):
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True)
class PrintPhoto(JsonModel):
    image_id: str
    crop: CropRect | None = None
    crop_aspect_ratio: float | None = None


@dataclass(frozen=True)
class SheetLayout(JsonModel):
    photo_size_id: str
    photos_per_page: int | None = None


@dataclass(frozen=True)
class PageMargins(JsonModel):
    top_mm: float = 0.0
    right_mm: float = 0.0
    bottom_mm: float = 0.0
    left_mm: float = 0.0


@dataclass
class PrintOption(JsonModel):
    id: str
    label: str
    semantic_label: str | None = None

    def to_dict(self) -> dict[str, Any]:
        result = super().to_dict()
        if self.semantic_label is None:
            result.pop("semanticLabel")
        return result


@dataclass
class PrintSettings(JsonModel):
    printer_name: str
    paper_size_id: str
    width_mm: float
    height_mm: float
    fit_mode: FitMode
    media_type_id: str
    quality_id: str
    borderless: bool
    profile_id: str | None
    rendering_intent: RenderingIntent
    color_owner: ColorOwner
    borderless_expansion_id: str | None = None
    borderless_expansion_mm: float | None = None
    high_speed: bool | None = None
    color_mode_id: str | None = None
    margins: PageMargins = field(default_factory=PageMargins)
    orientation_mode: OrientationMode | None = None
    copies: int = 1

    def to_dict(self) -> dict[str, Any]:
        result = super().to_dict()
        if self.borderless_expansion_id is None and self.borderless_expansion_mm is None:
            result.pop("borderlessExpansionId")
            result.pop("borderlessExpansionMm")
        if self.high_speed is None:
            result.pop("highSpeed")
        if self.color_mode_id is None:
            result.pop("colorModeId")
        if self.orientation_mode is None:
            result.pop("orientationMode")
        return result


@dataclass
class PrinterSummary(JsonModel):
    name: str
    is_default: bool


@dataclass
class PaperSizeOption(JsonModel):
    id: str
    label: str
    width_mm: float | None
    height_mm: float | None


@dataclass
class HighSpeedCapability(JsonModel):
    enabled_option_id: str
    disabled_option_id: str
    default_enabled: bool


@dataclass
class ColorModeCapability(JsonModel):
    modes: list[PrintOption]
    default_mode_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        result = super().to_dict()
        if self.default_mode_id is None:
            result.pop("defaultModeId")
        return result


@dataclass
class PrinterCapabilities(JsonModel):
    paper_sizes: list[PaperSizeOption]
    media_types: list[PrintOption]
    quality_levels: list[PrintOption]
    supports_borderless: bool
    color_owners: list[ColorOwner]
    borderless_paper_size_id: str | None = None
    borderless_media_type_id: str | None = None
    borderless_expansions: list["BorderlessExpansionOption"] = field(default_factory=list)
    default_borderless_expansion_id: str | None = None
    borderless_default: bool = False
    high_speed: HighSpeedCapability | None = None
    color_mode: ColorModeCapability | None = None

    def to_dict(self) -> dict[str, Any]:
        result = super().to_dict()
        if self.high_speed is None:
            result.pop("highSpeed")
        if self.color_mode is None:
            result.pop("colorMode")
        if (
            not self.supports_borderless
            or self.borderless_paper_size_id is None
            or self.borderless_media_type_id is None
            or not self.borderless_expansions
        ):
            result.pop("borderlessPaperSizeId")
            result.pop("borderlessMediaTypeId")
            result.pop("borderlessExpansions")
            result.pop("defaultBorderlessExpansionId")
            result.pop("borderlessDefault")
        return result


@dataclass
class BorderlessExpansionOption(JsonModel):
    id: str
    label: str
    amount_mm: float | None = None


@dataclass
class PreviewResult(JsonModel):
    preview_data_url: str
    ppi: float
    gamut_warnings: list[str]
    warnings: list[str]
    settings_revision: str
    soft_proof_applied: bool
    preview_pages: list[str] = field(default_factory=list)
    layout: dict[str, Any] | None = None
    hard_margins_mm: PageMargins | None = None

    def to_dict(self) -> dict[str, Any]:
        result = super().to_dict()
        if not self.preview_pages:
            result.pop("previewPages")
        if self.layout is None:
            result.pop("layout")
        return result


@dataclass
class Profile(JsonModel):
    id: str
    name: str
    printer_name: str | None
    paper_name: str | None


@dataclass
class PrintPreset(JsonModel):
    id: str
    name: str
    settings: PrintSettings


@dataclass
class PrintJob(JsonModel):
    id: str
    status: PrintJobStatus
    progress_percent: float
    can_cancel: bool
    error_message: str | None = None
    printer_name: str | None = None
    image_summary: str | None = None
    created_at: str | None = None
    submitted_at: str | None = None
    spooler_job_id: int | None = None
    can_pause: bool = False
    can_resume: bool = False
    status_message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        result = super().to_dict()
        for field_name in (
            "error_message",
            "printer_name",
            "image_summary",
            "created_at",
            "submitted_at",
            "spooler_job_id",
            "status_message",
        ):
            if getattr(self, field_name) is None:
                result.pop(_camel_case(field_name))
        return result


@dataclass
class PrintLogEntry(JsonModel):
    timestamp: str
    image_file_name: str
    printer_name: str
    paper_name: str
    profile_name: str | None
    job_status: PrintJobStatus
