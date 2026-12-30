"""Local print-agent package foundation for PhotoMaster."""

from .errors import AgentError
from .models import (
    ColorOwner,
    FitMode,
    ImageMetadata,
    PaperSizeOption,
    PreviewResult,
    PrintJob,
    PrintJobStatus,
    PrintLogEntry,
    PrintOption,
    PrintPreset,
    PrintSettings,
    PrinterCapabilities,
    PrinterSummary,
    Profile,
    RenderingIntent,
    SessionResponse,
)

__version__ = "0.1.0"

__all__ = [
    "AgentError",
    "ColorOwner",
    "FitMode",
    "ImageMetadata",
    "PaperSizeOption",
    "PreviewResult",
    "PrintJob",
    "PrintJobStatus",
    "PrintLogEntry",
    "PrintOption",
    "PrintPreset",
    "PrintSettings",
    "PrinterCapabilities",
    "PrinterSummary",
    "Profile",
    "RenderingIntent",
    "SessionResponse",
    "__version__",
]
