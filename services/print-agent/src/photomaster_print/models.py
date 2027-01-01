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


class PrintJobStatus(str, Enum):
    QUEUED = "queued"
    PRINTING = "printing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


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


@dataclass(frozen=True)
class SheetLayout(JsonModel):
    photo_size_id: str
    photos_per_page: int | None = None


@dataclass
class PrintOption(JsonModel):
    id: str
    label: str
    semantic_label: str | None = None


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
class PrinterCapabilities(JsonModel):
    paper_sizes: list[PaperSizeOption]
    media_types: list[PrintOption]
    quality_levels: list[PrintOption]
    supports_borderless: bool
    color_owners: list[ColorOwner]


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

    def to_dict(self) -> dict[str, Any]:
        result = super().to_dict()
        if self.error_message is None:
            result.pop("errorMessage")
        return result


@dataclass
class PrintLogEntry(JsonModel):
    timestamp: str
    image_file_name: str
    printer_name: str
    paper_name: str
    profile_name: str | None
    job_status: PrintJobStatus
