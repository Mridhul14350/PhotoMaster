"""Windows printer enumeration using driver-reported DeviceCapabilities."""

from ..errors import AgentError
from ..models import (
    ColorOwner,
    FitMode,
    PaperSizeOption,
    PrintOption,
    PrintSettings,
    PrinterCapabilities,
    PrinterSummary,
    RenderingIntent,
)
from .base import PrinterAdapter


class WindowsPrinterAdapter(PrinterAdapter):
    def __init__(self, win32print_module=None, win32con_module=None) -> None:
        try:
            if win32print_module is None:
                import win32print as win32print_module
            if win32con_module is None:
                import win32con as win32con_module
        except ImportError as error:
            raise AgentError(
                "PRINTER_SUPPORT_UNAVAILABLE",
                "Windows printer support requires pywin32.",
                503,
            ) from error
        self._win32print = win32print_module
        self._win32con = win32con_module
        self._settings: dict[str, PrintSettings] = {}

    def list_printers(self) -> list[PrinterSummary]:
        api = self._win32print
        try:
            default_name = api.GetDefaultPrinter()
        except Exception:
            default_name = None
        records = api.EnumPrinters(
            api.PRINTER_ENUM_LOCAL | api.PRINTER_ENUM_CONNECTIONS,
            None,
            2,
        )
        return [
            PrinterSummary(record["pPrinterName"], record["pPrinterName"] == default_name)
            for record in records
            if record.get("pPrinterName")
        ]

    def get_capabilities(self, printer_name: str) -> PrinterCapabilities:
        record = self._printer_record(printer_name)
        api = self._win32print
        constants = self._win32con
        port_name = record.get("pPortName")

        def capability(constant_name: str):
            constant = getattr(constants, constant_name, None)
            if constant is None:
                return []
            try:
                value = api.DeviceCapabilities(printer_name, port_name, constant)
            except Exception:
                return []
            return list(value) if value is not None else []

        paper_ids = capability("DC_PAPERS")
        paper_names = capability("DC_PAPERNAMES")
        paper_sizes = capability("DC_PAPERSIZE")
        papers = []
        for index in range(max(len(paper_ids), len(paper_names))):
            paper_id = paper_ids[index] if index < len(paper_ids) else None
            paper_name = paper_names[index] if index < len(paper_names) else None
            size = paper_sizes[index] if index < len(paper_sizes) else None
            width_mm = height_mm = None
            if size and len(size) >= 2 and size[0] > 0 and size[1] > 0:
                width_mm, height_mm = size[0] / 10, size[1] / 10
            option_id = str(paper_id) if paper_id is not None else str(paper_name)
            papers.append(
                PaperSizeOption(
                    option_id,
                    str(paper_name) if paper_name is not None else option_id,
                    width_mm,
                    height_mm,
                )
            )

        media_types = self._options(
            capability("DC_MEDIATYPES"),
            capability("DC_MEDIATYPENAMES"),
        )
        quality_levels = self._options(capability("DC_QUALITY"), [])
        quality_levels.extend(
            PrintOption(
                f"resolution:{x_dpi}x{y_dpi}",
                f"{x_dpi} × {y_dpi} dpi",
            )
            for x_dpi, y_dpi in capability("DC_ENUMRESOLUTIONS")
            if x_dpi > 0 and y_dpi > 0
        )

        return PrinterCapabilities(
            paper_sizes=papers,
            media_types=media_types,
            quality_levels=quality_levels,
            supports_borderless=False,
            color_owners=[ColorOwner.DRIVER],
        )

    def get_settings(self, printer_name: str) -> PrintSettings:
        if printer_name in self._settings:
            return self._settings[printer_name]

        record = self._printer_record(printer_name)
        devmode = record.get("pDevMode")
        capabilities = self.get_capabilities(printer_name)
        paper_id = self._devmode_value(devmode, "PaperSize")
        media_id = self._devmode_value(devmode, "MediaType")
        quality_id = self._devmode_value(devmode, "PrintQuality")
        y_resolution = self._devmode_value(devmode, "YResolution")
        paper = self._match_option(capabilities.paper_sizes, paper_id)
        media = self._match_option(capabilities.media_types, media_id)
        quality = self._match_option(capabilities.quality_levels, quality_id)
        if quality is None and isinstance(quality_id, int) and quality_id > 0:
            y_dpi = y_resolution if isinstance(y_resolution, int) and y_resolution > 0 else quality_id
            quality = self._match_option(
                capabilities.quality_levels,
                f"resolution:{quality_id}x{y_dpi}",
            )
        if (
            paper is None
            or paper.width_mm is None
            or paper.height_mm is None
            or media is None
            or quality is None
        ):
            raise AgentError(
                "PRINTER_SETTINGS_UNAVAILABLE",
                "The printer driver did not report complete default settings.",
                503,
            )

        return PrintSettings(
            printer_name=printer_name,
            paper_size_id=paper.id,
            width_mm=paper.width_mm,
            height_mm=paper.height_mm,
            fit_mode=FitMode.FIT,
            media_type_id=media.id,
            quality_id=quality.id,
            borderless=False,
            profile_id=None,
            rendering_intent=RenderingIntent.PERCEPTUAL,
            color_owner=ColorOwner.DRIVER,
        )

    def apply_settings(self, printer_name: str, settings: PrintSettings) -> None:
        self._printer_record(printer_name)
        if settings.printer_name != printer_name:
            raise AgentError(
                "PRINTER_SETTINGS_MISMATCH",
                "Settings must match the selected printer.",
                400,
            )
        # Keep app settings local; changing global Windows printer defaults affects other apps.
        self._settings[printer_name] = settings

    def _printer_record(self, printer_name: str) -> dict:
        records = self._win32print.EnumPrinters(
            self._win32print.PRINTER_ENUM_LOCAL
            | self._win32print.PRINTER_ENUM_CONNECTIONS,
            None,
            2,
        )
        for record in records:
            if record.get("pPrinterName") == printer_name:
                return record
        raise AgentError("PRINTER_NOT_FOUND", "Printer was not found.", 404)

    @staticmethod
    def _options(ids, names) -> list[PrintOption]:
        return [
            PrintOption(
                str(ids[index]) if index < len(ids) else str(names[index]),
                str(names[index]) if index < len(names) else str(ids[index]),
            )
            for index in range(max(len(ids), len(names)))
        ]

    @staticmethod
    def _devmode_value(devmode, name: str):
        if devmode is None:
            return None
        value = getattr(devmode, name, None)
        return value if value is not None else getattr(devmode, "dm" + name, None)

    @staticmethod
    def _match_option(options, value):
        if value is None:
            return None
        return next((option for option in options if option.id == str(value)), None)
