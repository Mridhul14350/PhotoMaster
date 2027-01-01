"""Windows GDI print submission using the validated driver settings."""

import copy
import math
import re
import threading
from collections.abc import Callable
from typing import Protocol

from PIL import Image

from ..errors import AgentError
from ..models import OrientationMode, PageMargins, PrintSettings
from .windows import (
    _apply_print_ticket_color_mode,
    _apply_print_ticket_expansion,
    _apply_print_ticket_high_speed,
    _driver_copy_limit,
)


_RESOLUTION = re.compile(r"^resolution:(\d+)x(\d+)$")


class PrintAdapter(Protocol):
    can_cancel: bool

    def get_resolution(self, settings: PrintSettings) -> tuple[int, int]:
        ...

    def submit(
        self,
        page: Image.Image,
        settings: PrintSettings,
        progress: Callable[[int], None],
        cancelled: threading.Event,
    ) -> None:
        ...


class GDIPrintAdapter:
    def __init__(
        self,
        win32print_module=None,
        win32ui_module=None,
        win32gui_module=None,
        win32con_module=None,
        imagewin_module=None,
        borderless_ticket_applier: Callable[[str, object, str], object] | None = None,
        high_speed_ticket_applier: Callable[[str, object, bool], object] | None = None,
        color_mode_ticket_applier: Callable[[str, object, str], object] | None = None,
    ) -> None:
        try:
            if win32print_module is None:
                import win32print as win32print_module
            if win32ui_module is None:
                import win32ui as win32ui_module
            if win32gui_module is None:
                import win32gui as win32gui_module
            if win32con_module is None:
                import win32con as win32con_module
            if imagewin_module is None:
                from PIL import ImageWin as imagewin_module
        except ImportError as error:
            raise AgentError(
                "PRINTER_SUPPORT_UNAVAILABLE",
                "Windows GDI printing requires pywin32.",
                503,
            ) from error

        self._win32print = win32print_module
        self._win32ui = win32ui_module
        self._win32gui = win32gui_module
        self._win32con = win32con_module
        self._imagewin = imagewin_module
        self._borderless_ticket_applier = (
            borderless_ticket_applier or _apply_print_ticket_expansion
        )
        self._high_speed_ticket_applier = (
            high_speed_ticket_applier or _apply_print_ticket_high_speed
        )
        self._color_mode_ticket_applier = (
            color_mode_ticket_applier or _apply_print_ticket_color_mode
        )
        self.can_cancel = callable(getattr(self._win32print, "SetAbortProc", None))
        self._lock = threading.Lock()
        self._dc = None
        self._native_copies_applied = False

    def get_resolution(self, settings: PrintSettings) -> tuple[int, int]:
        self._close_dc()
        dc = None
        try:
            devmode = self._configured_devmode(settings)
            handle = self._win32gui.CreateDC("WINSPOOL", settings.printer_name, None, devmode)
            dc = self._win32ui.CreateDCFromHandle(handle)
            dpi = (
                int(dc.GetDeviceCaps(self._win32con.LOGPIXELSX)),
                int(dc.GetDeviceCaps(self._win32con.LOGPIXELSY)),
            )
            if dpi[0] <= 0 or dpi[1] <= 0:
                raise ValueError("driver returned invalid resolution")
        except AgentError:
            if dc is not None:
                try:
                    dc.DeleteDC()
                except Exception:
                    pass
            raise
        except Exception as error:
            if dc is not None:
                try:
                    dc.DeleteDC()
                except Exception:
                    pass
            raise AgentError(
                "PRINTER_SETTINGS_UNAVAILABLE",
                "The selected printer settings could not be applied.",
                503,
            ) from error
        with self._lock:
            self._dc = dc
        return dpi

    def get_hard_margins(self, settings: PrintSettings) -> PageMargins | None:
        dc = None
        try:
            devmode = self._configured_devmode(settings)
            handle = self._win32gui.CreateDC("WINSPOOL", settings.printer_name, None, devmode)
            dc = self._win32ui.CreateDCFromHandle(handle)
            caps = self._win32con
            dpi_x = int(dc.GetDeviceCaps(caps.LOGPIXELSX))
            dpi_y = int(dc.GetDeviceCaps(caps.LOGPIXELSY))
            offset_x = int(dc.GetDeviceCaps(caps.PHYSICALOFFSETX))
            offset_y = int(dc.GetDeviceCaps(caps.PHYSICALOFFSETY))
            printable_width = int(dc.GetDeviceCaps(caps.HORZRES))
            printable_height = int(dc.GetDeviceCaps(caps.VERTRES))
            physical_width = int(dc.GetDeviceCaps(caps.PHYSICALWIDTH))
            physical_height = int(dc.GetDeviceCaps(caps.PHYSICALHEIGHT))
            margins_px = (
                offset_y,
                physical_width - offset_x - printable_width,
                physical_height - offset_y - printable_height,
                offset_x,
            )
            if min(dpi_x, dpi_y, physical_width, physical_height) <= 0 or min(margins_px) < 0:
                return None
            return PageMargins(
                top_mm=margins_px[0] * 25.4 / dpi_y,
                right_mm=margins_px[1] * 25.4 / dpi_x,
                bottom_mm=margins_px[2] * 25.4 / dpi_y,
                left_mm=margins_px[3] * 25.4 / dpi_x,
            )
        except Exception:
            # Hard-margin measurement is optional; the preview reports when it is unavailable.
            return None
        finally:
            if dc is not None:
                dc.DeleteDC()

    def submit(
        self,
        page: Image.Image,
        settings: PrintSettings,
        progress: Callable[[int], None],
        cancelled: threading.Event,
    ) -> None:
        self.submit_pages([page], settings, progress, cancelled)

    def submit_pages(
        self,
        pages: list[Image.Image],
        settings: PrintSettings,
        progress: Callable[[int], None],
        cancelled: threading.Event,
    ) -> None:
        self._submit_pages(pages, settings, progress, cancelled, None)

    def submit_pages_with_job_id(
        self,
        pages: list[Image.Image],
        settings: PrintSettings,
        progress: Callable[[int], None],
        cancelled: threading.Event,
        job_started: Callable[[int | None], None],
    ) -> None:
        self._submit_pages(pages, settings, progress, cancelled, job_started)

    def _submit_pages(
        self,
        pages: list[Image.Image],
        settings: PrintSettings,
        progress: Callable[[int], None],
        cancelled: threading.Event,
        job_started: Callable[[int], None] | None,
    ) -> None:
        if not pages:
            raise AgentError("PRINT_SUBMISSION_FAILED", "The print job has no pages.", 400)
        with self._lock:
            dc = self._dc
            self._dc = None
        if dc is None:
            raise AgentError(
                "PRINTER_SETTINGS_UNAVAILABLE",
                "Printer resolution must be selected before submission.",
                503,
            )

        document_started = False

        def abort_proc(*_args):
            return not cancelled.is_set()

        def abort_if_cancelled():
            nonlocal document_started
            if not cancelled.is_set():
                return
            if document_started:
                aborted = dc.AbortDoc()
                if aborted <= 0:
                    raise AgentError(
                        "PRINT_ABORT_FAILED",
                        "The printer did not confirm cancellation of this job.",
                        503,
                    )
                document_started = False
            raise AgentError(
                "PRINT_CANCELLED",
                "The printer acknowledged cancellation of this job.",
                409,
            )

        try:
            hdc = dc.GetHandleOutput()
            offset_x = int(dc.GetDeviceCaps(self._win32con.PHYSICALOFFSETX))
            offset_y = int(dc.GetDeviceCaps(self._win32con.PHYSICALOFFSETY))
            if offset_x < 0 or offset_y < 0:
                raise AgentError(
                    "PRINTER_SETTINGS_UNAVAILABLE",
                    "The printer did not report valid physical page offsets.",
                    503,
                )
            abort_if_cancelled()
            if self.can_cancel:
                self._win32print.SetAbortProc(hdc, abort_proc)
            spooler_job_id = dc.StartDoc("PhotoMaster print job")
            document_started = True
            if job_started is not None:
                job_started(
                    spooler_job_id
                    if isinstance(spooler_job_id, int) and spooler_job_id > 0
                    else None
                )
            progress(10)
            page_copies = 1 if self._native_copies_applied else settings.copies
            total_pages = len(pages) * page_copies
            for index in range(total_pages):
                page = pages[index % len(pages)]
                abort_if_cancelled()
                dc.StartPage()
                progress(50 if total_pages == 1 else 10 + round(80 * index / total_pages))
                abort_if_cancelled()
                dib = self._imagewin.Dib(page)
                # Printer DC coordinates start at the printable origin, not physical page origin.
                dib.draw(
                    hdc,
                    (
                        -offset_x,
                        -offset_y,
                        page.width - offset_x,
                        page.height - offset_y,
                    ),
                )
                abort_if_cancelled()
                dc.EndPage()
                abort_if_cancelled()
                progress(95 if total_pages == 1 else 10 + round(80 * (index + 1) / total_pages))
            dc.EndDoc()
            if total_pages > 1:
                progress(95)
            document_started = False
        except Exception as error:
            if isinstance(error, AgentError) and error.code in (
                "PRINT_CANCELLED",
                "PRINT_ABORT_FAILED",
            ):
                raise
            abort_succeeded = False
            if document_started:
                try:
                    abort_succeeded = dc.AbortDoc() > 0
                except Exception:
                    pass
                if abort_succeeded:
                    document_started = False
            if cancelled.is_set() and (abort_succeeded or not document_started):
                raise AgentError(
                    "PRINT_CANCELLED",
                    "The printer acknowledged cancellation of this job.",
                    409,
                ) from error
            raise AgentError(
                "PRINT_SUBMISSION_FAILED",
                "The selected printer could not complete the print job.",
                503,
            ) from error
        finally:
            try:
                dc.DeleteDC()
            except Exception:
                pass

    def get_spooler_job_status(self, printer_name: str, spooler_job_id: int) -> str | None:
        printer = None
        try:
            printer = self._win32print.OpenPrinter(printer_name)
            job = self._win32print.GetJob(printer, spooler_job_id, 2)
        except Exception:
            return None
        finally:
            if printer is not None:
                try:
                    self._win32print.ClosePrinter(printer)
                except Exception:
                    pass
        if not isinstance(job, dict):
            return None
        status = job.get("Status", 0)
        if isinstance(status, bool) or not isinstance(status, int):
            return None
        flags = self._win32print
        if status & getattr(flags, "JOB_STATUS_PAUSED", 0):
            return "paused"
        if status & getattr(flags, "JOB_STATUS_DELETED", 0):
            return "cancelled"
        if status & getattr(flags, "JOB_STATUS_ERROR", 0):
            return "failed"
        if status & getattr(flags, "JOB_STATUS_PRINTING", 0):
            return "printing"
        if status & (
            getattr(flags, "JOB_STATUS_SPOOLING", 0)
            | getattr(flags, "JOB_STATUS_QUEUED", 0)
            | getattr(flags, "JOB_STATUS_RESTART", 0)
        ):
            return "queued"
        if status & getattr(flags, "JOB_STATUS_PRINTED", 0):
            return "completed"
        if status & getattr(flags, "JOB_STATUS_COMPLETE", 0):
            return None
        return None

    def pause_spooler_job(self, printer_name: str, spooler_job_id: int) -> None:
        self._control_spooler_job(printer_name, spooler_job_id, "JOB_CONTROL_PAUSE")

    def resume_spooler_job(self, printer_name: str, spooler_job_id: int) -> None:
        self._control_spooler_job(printer_name, spooler_job_id, "JOB_CONTROL_RESUME")

    def cancel_spooler_job(self, printer_name: str, spooler_job_id: int) -> None:
        self._control_spooler_job(printer_name, spooler_job_id, "JOB_CONTROL_DELETE")

    def can_control_spooler_job(self, action: str) -> bool:
        control_name = {
            "pause": "JOB_CONTROL_PAUSE",
            "resume": "JOB_CONTROL_RESUME",
            "cancel": "JOB_CONTROL_DELETE",
        }.get(action)
        return (
            control_name is not None
            and callable(getattr(self._win32print, "SetJob", None))
            and getattr(self._win32print, control_name, None) is not None
        )

    def _control_spooler_job(
        self,
        printer_name: str,
        spooler_job_id: int,
        control_name: str,
    ) -> None:
        command = getattr(self._win32print, control_name, None)
        if command is None:
            raise AgentError(
                "PRINT_QUEUE_CONTROL_UNAVAILABLE",
                "The Windows print queue does not support this job control.",
                503,
            )
        printer = None
        try:
            printer = self._win32print.OpenPrinter(printer_name)
            result = self._win32print.SetJob(printer, spooler_job_id, 0, None, command)
            if result is False:
                raise RuntimeError("The print queue rejected the job control.")
        except Exception as error:
            raise AgentError(
                "PRINT_QUEUE_CONTROL_FAILED",
                "The print queue did not confirm the requested job control.",
                409,
            ) from error
        finally:
            if printer is not None:
                try:
                    self._win32print.ClosePrinter(printer)
                except Exception:
                    pass

    def close(self) -> None:
        """Release a prepared device context when a job exits before submission."""
        self._close_dc()

    def _configured_devmode(self, settings: PrintSettings):
        if settings.orientation_mode is OrientationMode.AUTO:
            raise AgentError(
                "INVALID_PRINT_SETTINGS",
                "Automatic paper orientation must be resolved from the photo before printing.",
                400,
            )
        if settings.borderless and (
            not settings.borderless_expansion_id
            or isinstance(settings.borderless_expansion_mm, bool)
            or not isinstance(settings.borderless_expansion_mm, (int, float))
            or not math.isfinite(settings.borderless_expansion_mm)
            or settings.borderless_expansion_mm <= 0
        ):
            raise AgentError(
                "UNSUPPORTED_BORDERLESS_SETTING",
                "Select a driver-reported borderless expansion for the selected paper and media.",
                400,
            )
        if not settings.borderless and (
            settings.borderless_expansion_id is not None
            or settings.borderless_expansion_mm is not None
        ):
            raise AgentError(
                "UNSUPPORTED_BORDERLESS_SETTING",
                "A borderless expansion cannot be selected while borderless printing is off.",
                400,
            )
        try:
            paper_size = int(settings.paper_size_id)
            media_type = int(settings.media_type_id)
        except (TypeError, ValueError) as error:
            raise AgentError(
                "PRINTER_SETTINGS_UNAVAILABLE",
                "The selected paper or media option cannot be applied by this driver.",
                503,
            ) from error

        quality_match = _RESOLUTION.fullmatch(settings.quality_id)
        if quality_match is not None:
            print_quality, y_resolution = map(int, quality_match.groups())
        else:
            try:
                print_quality = int(settings.quality_id)
            except (TypeError, ValueError) as error:
                raise AgentError(
                    "PRINTER_SETTINGS_UNAVAILABLE",
                    "The selected print quality cannot be applied by this driver.",
                    503,
                ) from error
            y_resolution = None

        printer = self._win32print.OpenPrinter(settings.printer_name)
        try:
            printer_info = self._win32print.GetPrinter(printer, 2)
            current = printer_info.get("pDevMode")
            if current is None:
                raise AgentError(
                    "PRINTER_SETTINGS_UNAVAILABLE",
                    "The printer driver did not provide settings for this print job.",
                    503,
                )
            try:
                devmode = copy.copy(current)
            except TypeError:
                # PyDEVMODEW is returned as a fresh object by GetPrinter and is not copyable.
                devmode = current
        finally:
            self._win32print.ClosePrinter(printer)

        landscape = (
            settings.orientation_mode is OrientationMode.LANDSCAPE
            if settings.orientation_mode is not None
            else settings.width_mm > settings.height_mm
        )
        devmode.PaperSize = paper_size
        devmode.Orientation = (
            self._win32con.DMORIENT_LANDSCAPE
            if landscape
            else self._win32con.DMORIENT_PORTRAIT
        )
        devmode.MediaType = media_type
        devmode.PrintQuality = print_quality
        fields = (
            self._win32con.DM_PAPERSIZE
            | self._win32con.DM_ORIENTATION
            | self._win32con.DM_MEDIATYPE
            | self._win32con.DM_PRINTQUALITY
        )
        if y_resolution is not None:
            devmode.YResolution = y_resolution
            fields |= self._win32con.DM_YRESOLUTION
        devmode.Fields = devmode.Fields | fields
        if settings.borderless:
            devmode = self._apply_borderless_ticket(settings, devmode)
        if settings.high_speed is not None:
            if not isinstance(settings.high_speed, bool):
                raise AgentError(
                    "UNSUPPORTED_PRINT_SETTINGS",
                    "The selected high-speed setting is invalid.",
                    400,
                )
            try:
                devmode = self._high_speed_ticket_applier(
                    settings.printer_name,
                    devmode,
                    settings.high_speed,
                )
            except Exception as error:
                raise AgentError(
                    "UNSUPPORTED_PRINT_SETTINGS",
                    "The selected high-speed setting is not supported for this paper and media.",
                    400,
                ) from error
        if settings.color_mode_id is not None:
            if not isinstance(settings.color_mode_id, str) or not settings.color_mode_id:
                raise AgentError(
                    "UNSUPPORTED_PRINT_SETTINGS",
                    "The selected color mode is invalid.",
                    400,
                )
            try:
                applied = self._color_mode_ticket_applier(
                    settings.printer_name,
                    devmode,
                    settings.color_mode_id,
                )
                if applied is None:
                    raise ValueError("The driver did not apply the selected color mode.")
                devmode = applied
            except Exception as error:
                raise AgentError(
                    "UNSUPPORTED_PRINT_SETTINGS",
                    "The selected color mode is not supported for this paper and media.",
                    400,
                ) from error
        self._native_copies_applied = False
        copy_flag = getattr(self._win32con, "DM_COPIES", None)
        if copy_flag is not None and hasattr(devmode, "Copies"):
            copy_limit = _driver_copy_limit(
                self._win32print,
                self._win32con,
                settings.printer_name,
                printer_info.get("pPortName"),
                devmode,
            )
            self._native_copies_applied = (
                copy_limit is not None and copy_limit >= settings.copies
            )
            devmode.Copies = settings.copies if self._native_copies_applied else 1
            devmode.Fields = devmode.Fields | copy_flag
        return devmode

    def _apply_borderless_ticket(self, settings: PrintSettings, devmode):
        try:
            applied = self._borderless_ticket_applier(
                settings.printer_name,
                devmode,
                settings.borderless_expansion_id,
            )
        except AgentError:
            raise
        except Exception as error:
            raise AgentError(
                "UNSUPPORTED_BORDERLESS_SETTING",
                "The selected driver could not apply this borderless expansion.",
                400,
            ) from error
        if applied is None:
            raise AgentError(
                "UNSUPPORTED_BORDERLESS_SETTING",
                "The selected driver did not apply this borderless expansion.",
                400,
            )
        return applied

    def _close_dc(self) -> None:
        with self._lock:
            dc = self._dc
            self._dc = None
        if dc is not None:
            try:
                dc.DeleteDC()
            except Exception:
                pass
