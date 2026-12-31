"""Windows printer enumeration using driver-reported DeviceCapabilities."""

import os
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable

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


def _query_print_capabilities_xml(printer_name: str) -> bytes | None:
    """Query the Windows Print Schema without changing printer defaults."""
    if os.name != "nt":
        return None

    import ctypes
    from ctypes import wintypes

    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    prntvpt = ctypes.WinDLL("prntvpt.dll", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    co_initialize = ole32.CoInitializeEx
    co_initialize.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    co_initialize.restype = ctypes.c_long
    init_result = co_initialize(None, 0)
    changed_mode = ctypes.c_long(0x80010106).value
    if init_result < 0 and init_result != changed_mode:
        return None

    provider = ctypes.c_void_p()
    stream = ctypes.c_void_p()
    try:
        open_provider = prntvpt.PTOpenProvider
        open_provider.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        open_provider.restype = ctypes.c_long
        if open_provider(printer_name, 1, ctypes.byref(provider)) < 0:
            return None

        create_stream = ole32.CreateStreamOnHGlobal
        create_stream.argtypes = [
            ctypes.c_void_p,
            wintypes.BOOL,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        create_stream.restype = ctypes.c_long
        if create_stream(None, True, ctypes.byref(stream)) < 0:
            return None

        get_capabilities = prntvpt.PTGetPrintCapabilities
        get_capabilities.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        get_capabilities.restype = ctypes.c_long
        if get_capabilities(provider, None, stream, None) < 0:
            return None

        get_hglobal = ole32.GetHGlobalFromStream
        get_hglobal.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        get_hglobal.restype = ctypes.c_long
        hglobal = ctypes.c_void_p()
        if get_hglobal(stream, ctypes.byref(hglobal)) < 0:
            return None

        vtable = ctypes.cast(
            stream,
            ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)),
        ).contents
        seek = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.c_longlong,
            wintypes.DWORD,
            ctypes.POINTER(ctypes.c_ulonglong),
        )(vtable[5])
        stream_length = ctypes.c_ulonglong()
        if seek(stream, 0, 2, ctypes.byref(stream_length)) < 0 or not stream_length.value:
            return None

        global_lock = kernel32.GlobalLock
        global_lock.argtypes = [ctypes.c_void_p]
        global_lock.restype = ctypes.c_void_p
        data_pointer = global_lock(hglobal)
        if not data_pointer:
            return None
        try:
            return ctypes.string_at(data_pointer, stream_length.value)
        finally:
            kernel32.GlobalUnlock(hglobal)
    except Exception:
        return None
    finally:
        if stream.value:
            vtable = ctypes.cast(
                stream,
                ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)),
            ).contents
            release = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(vtable[2])
            release(stream)
        if provider.value:
            close_provider = prntvpt.PTCloseProvider
            close_provider.argtypes = [ctypes.c_void_p]
            close_provider.restype = ctypes.c_long
            close_provider(provider)
        if init_result >= 0:
            ole32.CoUninitialize()


def _reports_borderless(capabilities_xml: bytes | str | None) -> bool:
    if not capabilities_xml:
        return False
    try:
        root = ElementTree.fromstring(capabilities_xml)
    except (ElementTree.ParseError, TypeError, ValueError):
        return False

    def local_name(value: str) -> str:
        return value.rsplit("}", 1)[-1].rsplit(":", 1)[-1]

    for feature in root.iter():
        if (
            local_name(feature.tag) == "Feature"
            and local_name(feature.attrib.get("name", "")) == "PageBorderless"
        ):
            return any(
                local_name(option.tag) == "Option"
                and local_name(option.attrib.get("name", "")) == "Borderless"
                for option in feature
            )
    return False


class WindowsPrinterAdapter(PrinterAdapter):
    def __init__(
        self,
        win32print_module=None,
        win32con_module=None,
        print_ticket_query: Callable[[str], bytes | str | None] | None = None,
    ) -> None:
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
        self._print_ticket_query = (
            print_ticket_query
            if print_ticket_query is not None
            else _query_print_capabilities_xml
        )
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
            if isinstance(size, dict):
                width, height = size.get("x"), size.get("y")
            elif size and len(size) >= 2:
                width, height = size[0], size[1]
            else:
                width = height = None
            if (
                isinstance(width, (int, float))
                and not isinstance(width, bool)
                and isinstance(height, (int, float))
                and not isinstance(height, bool)
                and width > 0
                and height > 0
            ):
                width_mm, height_mm = width / 10, height / 10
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
        for option in quality_levels:
            semantic_label = {
                "-3": "Standard",
                "-4": "High Quality",
            }.get(option.id)
            if semantic_label is not None:
                option.semantic_label = semantic_label
        for resolution in capability("DC_ENUMRESOLUTIONS"):
            if isinstance(resolution, dict):
                x_dpi = resolution.get("xdpi")
                y_dpi = resolution.get("ydpi")
            elif isinstance(resolution, (list, tuple)) and len(resolution) >= 2:
                x_dpi, y_dpi = resolution[:2]
            else:
                continue
            if (
                isinstance(x_dpi, (int, float))
                and not isinstance(x_dpi, bool)
                and isinstance(y_dpi, (int, float))
                and not isinstance(y_dpi, bool)
                and x_dpi > 0
                and y_dpi > 0
            ):
                quality_levels.append(
                    PrintOption(
                        f"resolution:{x_dpi}x{y_dpi}",
                        f"{x_dpi} × {y_dpi} dpi",
                    )
                )
        if not quality_levels:
            devmode = record.get("pDevMode")
            print_quality = self._devmode_value(devmode, "PrintQuality")
            if isinstance(print_quality, int) and not isinstance(print_quality, bool):
                if print_quality < 0:
                    quality_levels.append(PrintOption(str(print_quality), "Driver default"))
                elif print_quality > 0:
                    y_resolution = self._devmode_value(devmode, "YResolution")
                    y_dpi = (
                        y_resolution
                        if isinstance(y_resolution, int)
                        and not isinstance(y_resolution, bool)
                        and y_resolution > 0
                        else print_quality
                    )
                    quality_levels.append(
                        PrintOption(
                            f"resolution:{print_quality}x{y_dpi}",
                            f"{print_quality} × {y_dpi} dpi",
                        )
                    )
        try:
            borderless_xml = self._print_ticket_query(printer_name)
        except Exception:
            borderless_xml = None

        return PrinterCapabilities(
            paper_sizes=papers,
            media_types=media_types,
            quality_levels=quality_levels,
            supports_borderless=_reports_borderless(borderless_xml),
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
