import ctypes
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from ctypes import wintypes
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from photomaster_print.errors import AgentError
from photomaster_print.images import ImageStore
from photomaster_print.imaging.preview import compose_print_page
from photomaster_print.jobs import JobService
from photomaster_print.models import (
    ColorOwner,
    BorderlessExpansionOption,
    FitMode,
    OrientationMode,
    PageMargins,
    PaperSizeOption,
    PrintJobStatus,
    PrintOption,
    PrintSettings,
    PrinterCapabilities,
    RenderingIntent,
)
from photomaster_print.printers.gdi import GDIPrintAdapter
from photomaster_print.printers.windows import (
    _apply_print_ticket_option,
    _delta_ticket,
    _encode_ticket_option,
)
from photomaster_print.storage import StateStore


SETTINGS = PrintSettings(
    "Photo Printer",
    "photo-4x6",
    25.4,
    50.8,
    FitMode.FIT,
    "photo-paper",
    "high",
    False,
    None,
    RenderingIntent.PERCEPTUAL,
    ColorOwner.DRIVER,
)
GDI_SETTINGS = PrintSettings(
    "Photo Printer",
    "119",
    25.4,
    50.8,
    FitMode.FIT,
    "1",
    "resolution:300x600",
    False,
    None,
    RenderingIntent.PERCEPTUAL,
    ColorOwner.DRIVER,
)
CAPABILITIES = PrinterCapabilities(
    [PaperSizeOption("photo-4x6", "Custom photo paper", 25.4, 50.8)],
    [PrintOption("photo-paper", "Photo Paper")],
    [PrintOption("high", "High")],
    False,
    [ColorOwner.DRIVER],
)
GDI_CAPABILITIES = PrinterCapabilities(
    [PaperSizeOption("119", "Custom photo paper", 25.4, 50.8)],
    [PrintOption("1", "Photo Paper")],
    [PrintOption("resolution:300x600", "300 × 600 dpi")],
    False,
    [ColorOwner.DRIVER],
)


class FakePrinterService:
    def __init__(self, capabilities=CAPABILITIES):
        self.capabilities = capabilities

    def get_capabilities(self, printer_name, paper_size_id=None, media_type_id=None):
        return self.capabilities


class FakeGdiContext:
    def __init__(self):
        self.calls = []
        self.started_page = None
        self.ended_document = None

    def StartDoc(self, name):
        self.calls.append(("start_doc", name))

    def StartPage(self):
        self.calls.append(("start_page",))
        if self.started_page is not None:
            self.started_page()

    def EndPage(self):
        self.calls.append(("end_page",))

    def EndDoc(self):
        self.calls.append(("end_doc",))
        if self.ended_document is not None:
            self.ended_document()

    def AbortDoc(self):
        self.calls.append(("abort_doc",))
        return 1

    def DeleteDC(self):
        self.calls.append(("delete_dc",))

    def GetDeviceCaps(self, capability):
        return {
            10: 300,
            11: 600,
            12: 11,
            13: 17,
            14: 1000,
            15: 2000,
            16: 1022,
            17: 2034,
        }[capability]

    def GetHandleOutput(self):
        return 17


class FakeDevMode:
    def __init__(self):
        self.PaperSize = 1
        self.Orientation = 1
        self.MediaType = 1
        self.PrintQuality = 300
        self.YResolution = 300
        self.Copies = 1
        self.Fields = 0


class FakeWin32Print:
    def __init__(self):
        self.devmode = FakeDevMode()
        self.abort_proc = None

    def OpenPrinter(self, printer_name):
        return printer_name

    def GetPrinter(self, printer, level):
        return {"pDevMode": self.devmode, "pPortName": "LPT1:"}

    def ClosePrinter(self, printer):
        pass

    def SetAbortProc(self, hdc, callback):
        self.abort_proc = callback


class FakeWin32Gui:
    def __init__(self):
        self.created_with = None

    def CreateDC(self, *args):
        self.created_with = args
        return 23


class FakeWin32Ui:
    def __init__(self):
        self.context = FakeGdiContext()

    def CreateDCFromHandle(self, handle):
        return self.context


class FakeImageWin:
    def __init__(self):
        self.drawn = []

    def Dib(self, image):
        owner = self

        class FakeDib:
            def draw(self, hdc, target):
                owner.drawn.append((image, hdc, target))

        return FakeDib()


def _gdi_adapter():
    printer = FakeWin32Print()
    ui = FakeWin32Ui()
    gui = FakeWin32Gui()
    con = SimpleNamespace(
        LOGPIXELSX=10,
        LOGPIXELSY=11,
        PHYSICALOFFSETX=12,
        PHYSICALOFFSETY=13,
        DMORIENT_LANDSCAPE=2,
        DMORIENT_PORTRAIT=1,
        DM_PAPERSIZE=1,
        DM_ORIENTATION=2,
        DM_MEDIATYPE=4,
        DM_PRINTQUALITY=8,
        DM_YRESOLUTION=16,
        DC_COPIES=20,
        DM_COPIES=32,
        HORZRES=14,
        VERTRES=15,
        PHYSICALWIDTH=16,
        PHYSICALHEIGHT=17,
    )
    imagewin = FakeImageWin()
    adapter = GDIPrintAdapter(printer, ui, gui, con, imagewin)
    return adapter, printer, ui, gui, imagewin, con


class GdiComposerIntegrationTests(unittest.TestCase):
    def test_submission_captures_spooler_id_and_queue_controls_use_set_job(self):
        adapter, printer, ui, _gui, _imagewin, _con = _gdi_adapter()
        adapter.get_resolution(GDI_SETTINGS)
        ui.context.StartDoc = lambda _name: 47
        captured_ids = []
        with Image.new("RGB", (4, 6), "white") as page:
            adapter.submit_pages_with_job_id(
                [page],
                GDI_SETTINGS,
                lambda _value: None,
                threading.Event(),
                captured_ids.append,
            )

        printer.JOB_STATUS_PAUSED = 1
        printer.JOB_STATUS_DELETED = 2
        printer.JOB_STATUS_ERROR = 4
        printer.JOB_STATUS_PRINTING = 8
        printer.JOB_STATUS_SPOOLING = 16
        printer.JOB_STATUS_QUEUED = 32
        printer.JOB_STATUS_RESTART = 64
        printer.JOB_STATUS_COMPLETE = 128
        printer.JOB_STATUS_PRINTED = 256
        printer.GetJob = lambda _handle, job_id, _level: {
            "JobId": job_id,
            "Status": printer.JOB_STATUS_PAUSED,
        }
        printer.JOB_CONTROL_PAUSE = 10
        printer.JOB_CONTROL_DELETE = 11
        calls = []
        printer.SetJob = lambda *args: calls.append(args)

        self.assertEqual(captured_ids, [47])
        self.assertEqual(adapter.get_spooler_job_status(SETTINGS.printer_name, 47), "paused")
        adapter.pause_spooler_job(SETTINGS.printer_name, 47)
        self.assertEqual(calls[0][1:], (47, 0, None, printer.JOB_CONTROL_PAUSE))
        adapter.cancel_spooler_job(SETTINGS.printer_name, 47)
        self.assertEqual(calls[1][4], printer.JOB_CONTROL_DELETE)

    def test_missing_spooler_job_is_not_reported_as_completed(self):
        adapter, printer, _ui, _gui, _imagewin, _con = _gdi_adapter()

        def missing_job(_handle, _job_id, _level):
            raise OSError("job disappeared")

        printer.GetJob = missing_job

        self.assertIsNone(adapter.get_spooler_job_status(SETTINGS.printer_name, 52))

    def test_spooler_complete_flag_does_not_confirm_printed_output(self):
        adapter, printer, _ui, _gui, _imagewin, _con = _gdi_adapter()
        printer.JOB_STATUS_COMPLETE = 128
        printer.JOB_STATUS_PRINTED = 256
        status = {"value": printer.JOB_STATUS_COMPLETE}
        printer.GetJob = lambda _handle, _job_id, _level: {"Status": status["value"]}

        self.assertIsNone(adapter.get_spooler_job_status(SETTINGS.printer_name, 52))

        status["value"] = printer.JOB_STATUS_PRINTED
        self.assertEqual(adapter.get_spooler_job_status(SETTINGS.printer_name, 52), "completed")

    def test_submission_without_a_spooler_id_is_reported_as_unconfirmed(self):
        adapter, _printer, ui, _gui, _imagewin, _con = _gdi_adapter()
        adapter.get_resolution(GDI_SETTINGS)
        ui.context.StartDoc = lambda _name: 0
        captured_ids = []
        with Image.new("RGB", (4, 6), "white") as page:
            adapter.submit_pages_with_job_id(
                [page],
                GDI_SETTINGS,
                lambda _value: None,
                threading.Event(),
                captured_ids.append,
            )

        self.assertEqual(captured_ids, [None])

    def test_high_speed_ticket_application_does_not_require_borderless(self):
        class NativeFunction:
            def __init__(self, result):
                self.result = result

            def __call__(self, *args):
                return self.result

        native_api = SimpleNamespace(
            PTMergeAndValidatePrintTicket=NativeFunction(0x00040001),
            PTConvertPrintTicketToDevMode=NativeFunction(-1),
        )
        state = (
            ctypes,
            wintypes,
            SimpleNamespace(),
            native_api,
            SimpleNamespace(),
            1,
            ctypes.c_void_p(1),
        )
        option_id = _encode_ticket_option(
            ("urn:printer-vendor", "HighSpeedPrinting"),
            ("urn:printer-vendor", "On"),
        )
        merged_ticket = b"""\
            <psf:PrintTicket
                xmlns:psf="http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework"
                xmlns:vendor="urn:printer-vendor">
              <psf:Feature name="vendor:HighSpeedPrinting">
                <psf:Option name="vendor:On" />
              </psf:Feature>
            </psf:PrintTicket>
        """

        with (
            patch("photomaster_print.printers.windows.os.name", "nt"),
            patch("photomaster_print.printers.windows._devmode_to_print_ticket_xml", return_value=b"<ticket/>"),
            patch("photomaster_print.printers.windows._with_print_ticket_provider", return_value=state),
            patch("photomaster_print.printers.windows._new_stream", side_effect=[1, 2, 3]),
            patch("photomaster_print.printers.windows._stream_bytes", return_value=merged_ticket),
            patch("photomaster_print.printers.windows._release_com_object"),
            patch("photomaster_print.printers.windows._close_print_ticket_provider"),
        ):
            with self.assertRaisesRegex(OSError, "could not apply the requested PrintTicket setting"):
                _apply_print_ticket_option("Photo Printer", object(), option_id)

    def test_applies_high_speed_only_as_an_explicit_job_override(self):
        calls = []
        printer = FakeWin32Print()
        ui = FakeWin32Ui()
        gui = FakeWin32Gui()
        con = SimpleNamespace(
            LOGPIXELSX=10,
            LOGPIXELSY=11,
            PHYSICALOFFSETX=12,
            PHYSICALOFFSETY=13,
            DMORIENT_LANDSCAPE=2,
            DMORIENT_PORTRAIT=1,
            DM_PAPERSIZE=1,
            DM_ORIENTATION=2,
            DM_MEDIATYPE=4,
            DM_PRINTQUALITY=8,
            DM_YRESOLUTION=16,
        )
        adapter = GDIPrintAdapter(
            printer,
            ui,
            gui,
            con,
            FakeImageWin(),
            high_speed_ticket_applier=lambda name, devmode, enabled: (
                calls.append((name, devmode, enabled)) or devmode
            ),
        )
        adapter._configured_devmode(GDI_SETTINGS)
        self.assertEqual(calls, [])

        override = replace(GDI_SETTINGS)
        override.high_speed = True

        configured = adapter._configured_devmode(override)

        self.assertIs(calls[0][1], configured)
        self.assertEqual(calls[0][0], override.printer_name)
        self.assertTrue(calls[0][2])

    def test_color_mode_is_driver_managed(self):
        calls = []
        printer = FakeWin32Print()
        ui = FakeWin32Ui()
        gui = FakeWin32Gui()
        con = SimpleNamespace(
            LOGPIXELSX=10,
            LOGPIXELSY=11,
            PHYSICALOFFSETX=12,
            PHYSICALOFFSETY=13,
            DMORIENT_LANDSCAPE=2,
            DMORIENT_PORTRAIT=1,
            DM_PAPERSIZE=1,
            DM_ORIENTATION=2,
            DM_MEDIATYPE=4,
            DM_PRINTQUALITY=8,
            DM_YRESOLUTION=16,
        )
        adapter = GDIPrintAdapter(
            printer,
            ui,
            gui,
            con,
            FakeImageWin(),
            color_mode_ticket_applier=lambda name, devmode, option_id: (
                calls.append((name, devmode, option_id)) or devmode
            ),
        )
        color_option_id = _encode_ticket_option(
            (
                "http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords",
                "PageOutputColor",
            ),
            (
                "http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords",
                "Monochrome",
            ),
        )
        settings = replace(GDI_SETTINGS, color_mode_id=color_option_id)

        configured = adapter._configured_devmode(settings)
        page = compose_print_page(
            Image.new("RGB", (20, 40), (220, 80, 40)),
            settings,
            (300, 600),
        )

        self.assertEqual(calls, [("Photo Printer", configured, color_option_id)])
        self.assertEqual(page.getpixel((page.width // 2, page.height // 2)), (220, 80, 40))
        self.assertNotIn(
            b"PageBorderless",
            _delta_ticket(color_option_id),
        )

    def test_job_validator_accepts_only_the_reported_borderless_media_option(self):
        with tempfile.TemporaryDirectory() as directory:
            capabilities = replace(
                GDI_CAPABILITIES,
                supports_borderless=True,
                borderless_paper_size_id="119",
                borderless_media_type_id="1",
                borderless_expansions=[
                    BorderlessExpansionOption("driver-expansion", "Middle", 1.0)
                ],
            )
            service = JobService(
                ImageStore(),
                FakePrinterService(capabilities),
                _gdi_adapter()[0],
                StateStore(Path(directory) / "state.sqlite3"),
            )
            settings = replace(
                GDI_SETTINGS,
                borderless=True,
                borderless_expansion_id="driver-expansion",
                borderless_expansion_mm=1.0,
            )

            self.assertEqual(service._validate_settings(settings), "Custom photo paper")
            with self.assertRaises(AgentError) as raised:
                service._validate_settings(replace(settings, media_type_id="2"))

        self.assertEqual(raised.exception.code, "UNSUPPORTED_PRINT_SETTINGS")

    def test_job_submission_uses_shared_composer_at_selected_printer_dpi(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            photo = root / "photo.png"
            Image.new("RGB", (20, 30), "blue").save(photo)
            image_store = ImageStore()
            image_id = image_store.open_image(photo).id
            state_store = StateStore(root / "state.sqlite3")
            adapter, _, _, _, imagewin, _ = _gdi_adapter()
            service = JobService(
                image_store,
                FakePrinterService(GDI_CAPABILITIES),
                adapter,
                state_store,
            )
            original_composer = compose_print_page
            with patch(
                "photomaster_print.imaging.preview.compose_print_page",
                wraps=original_composer,
            ) as composer:
                # JobService must call the one shared physical-layout function.
                queued = service.create(image_id, GDI_SETTINGS)
                deadline = time.monotonic() + 3
                while service.get(queued.id).status not in (
                    PrintJobStatus.COMPLETED,
                    PrintJobStatus.FAILED,
                    PrintJobStatus.UNKNOWN,
                ) and time.monotonic() < deadline:
                    time.sleep(0.005)

            job = service.get(queued.id)
            self.assertEqual(job.status, PrintJobStatus.UNKNOWN)
            self.assertIn("not confirmed", job.status_message)
            composer.assert_called_once()
            self.assertEqual(
                composer.call_args.args[1],
                replace(GDI_SETTINGS, orientation_mode=OrientationMode.PORTRAIT),
            )
            self.assertEqual(composer.call_args.args[2], (300, 600))
            self.assertEqual(len(imagewin.drawn), 1)
            submitted_page, hdc, target = imagewin.drawn[0]
            self.assertEqual(submitted_page.size, (300, 1200))
            self.assertEqual(hdc, 17)
            self.assertEqual(target, (-11, -17, 289, 1183))

    def test_cancellation_after_resolution_closes_prepared_dc(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            photo = root / "photo.png"
            Image.new("RGB", (20, 30), "blue").save(photo)
            image_store = ImageStore()
            image_id = image_store.open_image(photo).id
            adapter, _, ui, _, _, _ = _gdi_adapter()
            service = JobService(
                image_store,
                FakePrinterService(GDI_CAPABILITIES),
                adapter,
                StateStore(root / "state.sqlite3"),
            )
            compose_started = threading.Event()
            release_composition = threading.Event()

            def blocked_composition(source, settings, dpi):
                compose_started.set()
                release_composition.wait(2)
                return Image.new("RGB", (20, 30), "blue")

            with patch(
                "photomaster_print.imaging.preview.compose_print_page",
                side_effect=blocked_composition,
            ):
                queued = service.create(image_id, GDI_SETTINGS)
                self.assertTrue(compose_started.wait(2))
                service.cancel(queued.id)
                release_composition.set()
                service.shutdown()

            self.assertEqual(service.get(queued.id).status, PrintJobStatus.CANCELLED)
            self.assertEqual(ui.context.calls.count(("delete_dc",)), 1)
            self.assertNotIn(("start_doc", "PhotoMaster print job"), ui.context.calls)

    def test_composition_failure_closes_prepared_dc(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            photo = root / "photo.png"
            Image.new("RGB", (20, 30), "blue").save(photo)
            image_store = ImageStore()
            image_id = image_store.open_image(photo).id
            adapter, _, ui, _, _, _ = _gdi_adapter()
            service = JobService(
                image_store,
                FakePrinterService(GDI_CAPABILITIES),
                adapter,
                StateStore(root / "state.sqlite3"),
            )

            with patch(
                "photomaster_print.imaging.preview.compose_print_page",
                side_effect=ValueError("composition failed"),
            ):
                queued = service.create(image_id, GDI_SETTINGS)
                deadline = time.monotonic() + 2
                while (
                    service.get(queued.id).status
                    not in (PrintJobStatus.FAILED, PrintJobStatus.COMPLETED)
                    and time.monotonic() < deadline
                ):
                    time.sleep(0.005)
                self.assertEqual(service.get(queued.id).status, PrintJobStatus.FAILED)
                service.shutdown()

            self.assertEqual(ui.context.calls.count(("delete_dc",)), 1)

    def test_shutdown_closes_any_prepared_dc_after_draining_jobs(self):
        with tempfile.TemporaryDirectory() as directory:
            adapter, _, ui, _, _, _ = _gdi_adapter()
            adapter.get_resolution(GDI_SETTINGS)
            service = JobService(
                ImageStore(),
                FakePrinterService(GDI_CAPABILITIES),
                adapter,
                StateStore(Path(directory) / "state.sqlite3"),
            )

            service.shutdown()

            self.assertEqual(ui.context.calls.count(("delete_dc",)), 1)


class GDIPrintAdapterTests(unittest.TestCase):
    def test_explicit_orientation_mode_sets_the_driver_devmode(self):
        adapter, _, _, gui, _, con = _gdi_adapter()
        settings = replace(
            GDI_SETTINGS,
            width_mm=50.8,
            height_mm=25.4,
            orientation_mode=OrientationMode.PORTRAIT,
        )

        adapter.get_resolution(settings)

        self.assertEqual(gui.created_with[3].Orientation, con.DMORIENT_PORTRAIT)

    def test_unresolved_auto_orientation_is_rejected_by_the_driver_adapter(self):
        adapter, _, _, _, _, _ = _gdi_adapter()
        settings = replace(GDI_SETTINGS, orientation_mode=OrientationMode.AUTO)

        with self.assertRaises(AgentError) as raised:
            adapter.get_resolution(settings)

        self.assertEqual(raised.exception.code, "INVALID_PRINT_SETTINGS")

    def test_reports_driver_hard_margins_in_millimetres(self):
        adapter, _, ui, _, _, _ = _gdi_adapter()

        margins = adapter.get_hard_margins(GDI_SETTINGS)

        self.assertEqual(
            margins,
            PageMargins(
                top_mm=17 / 600 * 25.4,
                right_mm=11 / 300 * 25.4,
                bottom_mm=17 / 600 * 25.4,
                left_mm=11 / 300 * 25.4,
            ),
        )
        self.assertIn(("delete_dc",), ui.context.calls)

    def test_reports_cancellation_unavailable_when_gdi_abort_callback_is_missing(self):
        printer = FakeWin32Print()
        printer.SetAbortProc = None

        adapter = GDIPrintAdapter(
            printer,
            FakeWin32Ui(),
            FakeWin32Gui(),
            SimpleNamespace(),
            FakeImageWin(),
        )

        self.assertFalse(adapter.can_cancel)

    def test_uses_driver_settings_before_returning_actual_dc_resolution(self):
        adapter, _, ui, gui, _, con = _gdi_adapter()
        settings = PrintSettings(
            SETTINGS.printer_name,
            "119",
            50.8,
            25.4,
            FitMode.FIT,
            "1",
            "resolution:600x300",
            False,
            None,
            RenderingIntent.PERCEPTUAL,
            ColorOwner.DRIVER,
        )

        dpi = adapter.get_resolution(settings)

        self.assertEqual(dpi, (300, 600))
        devmode = gui.created_with[3]
        self.assertEqual(gui.created_with[:3], ("WINSPOOL", settings.printer_name, None))
        self.assertEqual(devmode.PaperSize, 119)
        self.assertEqual(devmode.Orientation, con.DMORIENT_LANDSCAPE)
        self.assertEqual(devmode.MediaType, 1)
        self.assertEqual((devmode.PrintQuality, devmode.YResolution), (600, 300))
        self.assertEqual(
            devmode.Fields,
            con.DM_PAPERSIZE
            | con.DM_ORIENTATION
            | con.DM_MEDIATYPE
            | con.DM_PRINTQUALITY
            | con.DM_YRESOLUTION
            | con.DM_COPIES,
        )
        self.assertEqual(ui.context.calls, [])

    def test_submits_full_composed_page_through_gdi_without_a_dialog(self):
        adapter, _, ui, _, imagewin, _ = _gdi_adapter()
        adapter.get_resolution(GDI_SETTINGS)
        page = Image.new("RGB", (20, 40), "blue")
        progress = []

        adapter.submit(page, GDI_SETTINGS, progress.append, threading.Event())

        self.assertEqual(
            [call[0] for call in ui.context.calls],
            ["start_doc", "start_page", "end_page", "end_doc", "delete_dc"],
        )
        self.assertEqual(imagewin.drawn, [(page, 17, (-11, -17, 9, 23))])
        self.assertEqual(progress, [10, 50, 95])

    def test_copy_count_uses_driver_copies_when_the_driver_supports_them(self):
        adapter, printer, ui, gui, imagewin, con = _gdi_adapter()
        printer.DeviceCapabilities = lambda *_args: 99
        settings = replace(GDI_SETTINGS)
        settings.copies = 3

        adapter.get_resolution(settings)
        devmode = gui.created_with[3]
        self.assertEqual(getattr(devmode, "Copies", 1), 3)
        self.assertTrue(devmode.Fields & con.DM_COPIES)

        page = Image.new("RGB", (20, 40), "blue")
        adapter.submit_pages([page], settings, lambda _: None, threading.Event())

        self.assertEqual(
            [call[0] for call in ui.context.calls].count("start_page"),
            1,
        )
        self.assertEqual(imagewin.drawn[0][0], page)

    def test_copy_count_repeats_pages_in_one_document_when_driver_only_supports_one(self):
        adapter, _, ui, _, imagewin, _ = _gdi_adapter()
        settings = replace(GDI_SETTINGS)
        settings.copies = 3

        adapter.get_resolution(settings)
        page = Image.new("RGB", (20, 40), "blue")
        adapter.submit_pages([page], settings, lambda _: None, threading.Event())

        names = [call[0] for call in ui.context.calls]
        self.assertEqual(names.count("start_doc"), 1)
        self.assertEqual(names.count("end_doc"), 1)
        self.assertEqual(names.count("start_page"), 3)
        self.assertEqual(len(imagewin.drawn), 3)
        self.assertTrue(all(drawn[0] is page for drawn in imagewin.drawn))

    def test_submits_multiple_pages_inside_one_gdi_document(self):
        adapter, _, ui, _, imagewin, _ = _gdi_adapter()
        adapter.get_resolution(GDI_SETTINGS)
        pages = [Image.new("RGB", (20, 40), color) for color in ("red", "green", "blue")]

        adapter.submit_pages(pages, GDI_SETTINGS, lambda _: None, threading.Event())

        names = [call[0] for call in ui.context.calls]
        self.assertEqual(names.count("start_doc"), 1)
        self.assertEqual(names.count("end_doc"), 1)
        self.assertEqual(names.count("start_page"), 3)
        self.assertEqual(names.count("end_page"), 3)
        self.assertEqual([item[0] for item in imagewin.drawn], pages)

    def test_cancellation_after_page_start_aborts_without_drawing(self):
        adapter, _, ui, _, imagewin, _ = _gdi_adapter()
        adapter.get_resolution(GDI_SETTINGS)
        cancelled = threading.Event()
        ui.context.started_page = cancelled.set

        with self.assertRaises(AgentError) as raised:
            adapter.submit(
                Image.new("RGB", (20, 40)),
                GDI_SETTINGS,
                lambda _: None,
                cancelled,
            )

        self.assertEqual(raised.exception.code, "PRINT_CANCELLED")
        self.assertIn(("abort_doc",), ui.context.calls)
        self.assertFalse(imagewin.drawn)
        self.assertNotIn(("end_doc",), ui.context.calls)

    def test_cancel_signal_after_successful_enddoc_does_not_abort_completed_job(self):
        adapter, _, ui, _, _, _ = _gdi_adapter()
        adapter.get_resolution(GDI_SETTINGS)
        cancelled = threading.Event()
        ui.context.ended_document = cancelled.set

        adapter.submit(
            Image.new("RGB", (20, 40)),
            GDI_SETTINGS,
            lambda _: None,
            cancelled,
        )

        self.assertTrue(cancelled.is_set())
        self.assertIn(("end_doc",), ui.context.calls)
        self.assertNotIn(("abort_doc",), ui.context.calls)
    def test_borderless_is_applied_only_when_ticket_supports_it(self):
        adapter, _, _, gui, _, _ = _gdi_adapter()
        borderless = PrintSettings(
            GDI_SETTINGS.printer_name,
            GDI_SETTINGS.paper_size_id,
            GDI_SETTINGS.width_mm,
            GDI_SETTINGS.height_mm,
            GDI_SETTINGS.fit_mode,
            GDI_SETTINGS.media_type_id,
            GDI_SETTINGS.quality_id,
            True,
            GDI_SETTINGS.profile_id,
            GDI_SETTINGS.rendering_intent,
            GDI_SETTINGS.color_owner,
            "pt:reported-expansion",
            1.0,
        )
        applied = []

        def apply_ticket(settings, devmode):
            applied.append((settings, devmode))
            return devmode

        adapter._apply_borderless_ticket = apply_ticket
        adapter.get_resolution(borderless)

        self.assertEqual(len(applied), 1)
        self.assertEqual(applied[0][0], borderless)
        self.assertIs(applied[0][1], gui.created_with[3])

        unsupported_adapter, _, _, _, _, _ = _gdi_adapter()

        with self.assertRaises(AgentError) as raised:
            unsupported_adapter.get_resolution(borderless)

        self.assertEqual(raised.exception.code, "UNSUPPORTED_BORDERLESS_SETTING")


if __name__ == "__main__":
    unittest.main()
