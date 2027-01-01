import ctypes
import importlib.util
import tempfile
import unittest
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from photomaster_print.errors import AgentError
from photomaster_print.models import (
    BorderlessExpansionOption,
    ColorOwner,
    ColorModeCapability,
    FitMode,
    HighSpeedCapability,
    PaperSizeOption,
    PrintOption,
    PrintSettings,
    PrinterCapabilities,
    PrinterSummary,
    RenderingIntent,
)
from photomaster_print.printers.base import PrinterAdapter, PrinterService
from photomaster_print.printers.windows import (
    WindowsPrinterAdapter,
    _devmode_to_print_ticket_xml,
)
from photomaster_print.storage import StateStore


SETTINGS = PrintSettings(
    "Photo Printer",
    "photo-4x6",
    101.6,
    152.4,
    FitMode.FIT,
    "photo-paper",
    "high",
    False,
    None,
    RenderingIntent.PERCEPTUAL,
    ColorOwner.DRIVER,
)
CAPABILITIES = PrinterCapabilities(
    [PaperSizeOption("photo-4x6", "4 x 6 in", 101.6, 152.4)],
    [PrintOption("photo-paper", "Photo Paper")],
    [PrintOption("high", "High")],
    False,
    [ColorOwner.DRIVER],
)


class FakePrinterAdapter(PrinterAdapter):
    def __init__(self):
        self.applied = []
        self.capabilities = CAPABILITIES
        self.capability_contexts = []

    def list_printers(self):
        return [PrinterSummary("Photo Printer", True)]

    def get_capabilities(self, printer_name, paper_size_id=None, media_type_id=None):
        if printer_name != "Photo Printer":
            raise AgentError("PRINTER_NOT_FOUND", "Printer was not found.", 404)
        self.capability_contexts.append((printer_name, paper_size_id, media_type_id))
        if (
            paper_size_id == "photo-4x6"
            and media_type_id == "special-media"
        ):
            return replace(
                self.capabilities,
                media_types=[*self.capabilities.media_types, PrintOption(media_type_id, "Selected media")],
                supports_borderless=True,
                borderless_paper_size_id=paper_size_id,
                borderless_media_type_id=media_type_id,
                borderless_expansions=[
                    BorderlessExpansionOption("driver-expansion", "Middle", 1.0)
                ],
            )
        return self.capabilities

    def get_settings(self, printer_name):
        if printer_name != "Photo Printer":
            raise AgentError("PRINTER_NOT_FOUND", "Printer was not found.", 404)
        return SETTINGS

    def apply_settings(self, printer_name, settings):
        self.applied.append((printer_name, settings))


class PrinterServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.adapter = FakePrinterAdapter()
        self.store = StateStore(Path(self.temp_dir.name) / "state.sqlite3")
        self.service = PrinterService(self.adapter, self.store)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_lists_printers_from_adapter(self):
        self.assertEqual(self.service.list_printers(), [PrinterSummary("Photo Printer", True)])

    def test_uses_installed_default_printer_settings_when_unsaved(self):
        self.assertEqual(self.service.get_settings(), SETTINGS)
        self.assertIsNone(self.store.get_settings("Photo Printer"))

    def test_rejects_unknown_printer(self):
        with self.assertRaises(AgentError) as raised:
            self.service.get_capabilities("Unknown")

        self.assertEqual(raised.exception.code, "PRINTER_NOT_FOUND")
        self.assertEqual(raised.exception.status, 404)

    def test_get_capabilities_uses_selected_paper_and_media_context(self):
        capabilities = self.service.get_capabilities(
            "Photo Printer",
            paper_size_id="photo-4x6",
            media_type_id="special-media",
        )

        self.assertTrue(capabilities.supports_borderless)
        self.assertEqual(capabilities.borderless_paper_size_id, "photo-4x6")
        self.assertEqual(capabilities.borderless_media_type_id, "special-media")
        self.assertEqual(
            self.adapter.capability_contexts[-1],
            ("Photo Printer", "photo-4x6", "special-media"),
        )

    def test_save_settings_validates_borderless_in_selected_paper_media_context(self):
        settings = replace(
            SETTINGS,
            media_type_id="special-media",
            borderless=True,
            borderless_expansion_id="driver-expansion",
            borderless_expansion_mm=1.0,
        )

        self.service.save_settings("Photo Printer", settings)

        self.assertEqual(
            self.adapter.capability_contexts[-1],
            ("Photo Printer", "photo-4x6", "special-media"),
        )
        self.assertEqual(self.store.get_settings("Photo Printer"), settings)

    def test_rejects_unsupported_settings_before_apply_or_persist(self):
        invalid_settings = [
            replace(SETTINGS, printer_name="Unknown"),
            replace(SETTINGS, paper_size_id="unknown"),
            replace(SETTINGS, width_mm=100),
            replace(SETTINGS, width_mm=101.601),
            replace(SETTINGS, media_type_id="unknown"),
            replace(SETTINGS, quality_id="unknown"),
            replace(SETTINGS, borderless=True),
            replace(SETTINGS, color_owner=ColorOwner.APP),
        ]

        for invalid in invalid_settings:
            with self.subTest(settings=invalid):
                with self.assertRaises(AgentError):
                    self.service.save_settings(invalid.printer_name, invalid)
                self.assertEqual(self.adapter.applied, [])
                self.assertIsNone(self.store.get_settings("Photo Printer"))

    def test_unsupported_saved_high_speed_is_cleared_before_support_returns(self):
        saved = replace(SETTINGS)
        saved.high_speed = True
        self.store.save_settings("Photo Printer", saved)

        current = self.service.get_settings("Photo Printer")
        stored = self.store.get_settings("Photo Printer")
        self.adapter.capabilities = replace(
            CAPABILITIES,
            high_speed=HighSpeedCapability("high-speed-on", "high-speed-off", False),
        )
        refreshed = self.service.get_settings("Photo Printer")

        self.assertIsNone(current.high_speed)
        self.assertIsNone(stored.high_speed)
        self.assertIsNone(refreshed.high_speed)

    def test_high_speed_override_round_trips_local_settings(self):
        self.assertNotIn("highSpeed", SETTINGS.to_dict())
        saved = replace(SETTINGS)
        saved.high_speed = False
        self.store.save_settings("Photo Printer", saved)

        restored = self.store.get_settings("Photo Printer")

        self.assertEqual(restored, saved)

    def test_color_mode_override_is_validated_and_persisted(self):
        color_mode = ColorModeCapability(
            [
                PrintOption("driver-color", "Color", "Color"),
                PrintOption("driver-gray", "Grayscale", "Black and white"),
            ],
            "driver-color",
        )
        self.adapter.capabilities = replace(CAPABILITIES, color_mode=color_mode)
        selected = replace(SETTINGS, color_mode_id="driver-gray")

        self.service.save_settings("Photo Printer", selected)

        self.assertEqual(self.adapter.applied, [("Photo Printer", selected)])
        self.assertEqual(self.store.get_settings("Photo Printer"), selected)

    def test_unsupported_color_mode_is_rejected_before_apply_or_persist(self):
        unsupported = replace(SETTINGS, color_mode_id="driver-gray")

        with self.assertRaises(AgentError) as raised:
            self.service.save_settings("Photo Printer", unsupported)

        self.assertEqual(raised.exception.code, "UNSUPPORTED_PRINT_SETTINGS")
        self.assertEqual(self.adapter.applied, [])
        self.assertIsNone(self.store.get_settings("Photo Printer"))

    def test_unsupported_saved_color_mode_is_rejected_without_replacing_saved_value(self):
        saved = replace(SETTINGS, color_mode_id="driver-monochrome")
        self.store.save_settings("Photo Printer", saved)

        with self.assertRaises(AgentError) as raised:
            self.service.get_settings("Photo Printer")

        self.assertEqual(raised.exception.code, "UNSUPPORTED_PRINT_SETTINGS")
        self.assertEqual(self.store.get_settings("Photo Printer"), saved)

    def test_rejects_unsupported_high_speed_before_apply_or_persist(self):
        unsupported = replace(SETTINGS)
        unsupported.high_speed = True

        with self.assertRaises(AgentError) as raised:
            self.service.save_settings("Photo Printer", unsupported)

        self.assertEqual(raised.exception.code, "UNSUPPORTED_PRINT_SETTINGS")
        self.assertEqual(self.adapter.applied, [])
        self.assertIsNone(self.store.get_settings("Photo Printer"))

    def test_driver_borderless_claim_is_not_exposed_or_saved_as_agent_support(self):
        self.adapter.capabilities = replace(CAPABILITIES, supports_borderless=True)
        borderless = replace(SETTINGS, borderless=True)

        capabilities = self.service.get_capabilities("Photo Printer")

        self.assertFalse(capabilities.supports_borderless)
        with self.assertRaises(AgentError) as raised:
            self.service.save_settings("Photo Printer", borderless)

        self.assertEqual(raised.exception.code, "UNSUPPORTED_PRINT_SETTINGS")
        self.assertEqual(self.adapter.applied, [])
        self.assertIsNone(self.store.get_settings("Photo Printer"))

    def test_unprofiled_borderless_capability_keeps_legacy_payload_shape(self):
        payload = replace(CAPABILITIES, supports_borderless=True).to_dict()

        self.assertTrue(payload["supportsBorderless"])
        self.assertNotIn("borderlessPaperSizeId", payload)
        self.assertNotIn("borderlessExpansions", payload)

    def test_existing_borderless_setting_is_not_returned_as_usable(self):
        self.store.save_settings("Photo Printer", replace(SETTINGS, borderless=True))

        settings = self.service.get_settings("Photo Printer")

        self.assertFalse(settings.borderless)

    def test_applies_then_persists_valid_settings(self):
        self.service.save_settings("Photo Printer", SETTINGS)

        self.assertEqual(self.adapter.applied, [("Photo Printer", SETTINGS)])
        self.assertEqual(self.store.get_settings("Photo Printer"), SETTINGS)

    def test_accepts_exact_landscape_dimensions_swapped_from_driver_portrait_paper(self):
        landscape = replace(SETTINGS, width_mm=152.4, height_mm=101.6)

        self.service.save_settings("Photo Printer", landscape)

        self.assertEqual(self.adapter.applied, [("Photo Printer", landscape)])
        self.assertEqual(self.store.get_settings("Photo Printer"), landscape)

    def test_borderless_value_is_bound_to_exact_paper_media_and_option(self):
        expansion = BorderlessExpansionOption("driver-middle", "Middle", 1.0)
        self.adapter.capabilities = replace(
            CAPABILITIES,
            media_types=[
                PrintOption("photo-paper", "Photo Paper"),
                PrintOption("matte-paper", "Matte Paper"),
            ],
            supports_borderless=True,
            borderless_paper_size_id="photo-4x6",
            borderless_media_type_id="photo-paper",
            borderless_expansions=[expansion],
        )
        selected = replace(
            SETTINGS,
            borderless=True,
            borderless_expansion_id=expansion.id,
            borderless_expansion_mm=expansion.amount_mm,
        )

        self.service.save_settings("Photo Printer", selected)

        self.assertEqual(self.store.get_settings("Photo Printer"), selected)
        for unsupported in (
            replace(selected, media_type_id="matte-paper"),
            replace(selected, paper_size_id="other-paper"),
            replace(selected, borderless_expansion_id="other-expansion"),
            replace(selected, borderless_expansion_mm=1.1),
        ):
            with self.subTest(settings=unsupported):
                with self.assertRaises(AgentError):
                    self.service.save_settings("Photo Printer", unsupported)
                self.assertEqual(self.store.get_settings("Photo Printer"), selected)
        self.assertEqual(self.adapter.applied, [("Photo Printer", selected)])


class WindowsPrinterEnvironmentTests(unittest.TestCase):
    @unittest.skipUnless(
        importlib.util.find_spec("win32print"),
        "Windows adapter hardware check skipped: pywin32 is unavailable; "
        "injected fake-adapter tests cover printer service behavior.",
    )
    def test_windows_adapter_can_be_constructed_without_printing(self):
        adapter = WindowsPrinterAdapter()
        self.assertIsNotNone(adapter)


class UncopyableDevMode(SimpleNamespace):
    def __copy__(self):
        raise TypeError("DEVMODE cannot be copied")


class FakeWin32Con:
    DC_PAPERS = 2
    DC_PAPERSIZE = 3
    DM_PAPERSIZE = 2
    DM_MEDIATYPE = 0x02000000
    DC_ENUMRESOLUTIONS = 13
    DC_QUALITY = 8
    DC_PAPERNAMES = 16
    DC_MEDIATYPENAMES = 34
    DC_MEDIATYPES = 35


class FakeWin32Print:
    PRINTER_ENUM_LOCAL = 2
    PRINTER_ENUM_CONNECTIONS = 4

    def __init__(self):
        self.paper_sizes = [(1016, 1524), (0, 0)]
        self.resolutions = [(300, 300), (600, 600)]
        self.quality_levels = []
        self.record = {
            "pPrinterName": "Photo Printer",
            "pPortName": "USB001",
            "pDevMode": SimpleNamespace(
                PaperSize=119,
                MediaType=1,
                PrintQuality=300,
                YResolution=300,
                Fields=0,
            ),
        }

    def GetDefaultPrinter(self):
        return "Photo Printer"

    def EnumPrinters(self, flags, name, level):
        return [self.record]

    def DeviceCapabilities(self, printer_name, port_name, capability):
        self.assert_called_with = (printer_name, port_name)
        return {
            FakeWin32Con.DC_PAPERS: [119, 120],
            FakeWin32Con.DC_PAPERNAMES: ["4 x 6", "Unknown size"],
            FakeWin32Con.DC_PAPERSIZE: self.paper_sizes,
            FakeWin32Con.DC_MEDIATYPES: [1, 2],
            FakeWin32Con.DC_MEDIATYPENAMES: ["Photo", "Glossy"],
            FakeWin32Con.DC_ENUMRESOLUTIONS: self.resolutions,
            FakeWin32Con.DC_QUALITY: self.quality_levels,
        }.get(capability, [])


class WindowsPrinterAdapterTests(unittest.TestCase):
    def setUp(self):
        self.api = FakeWin32Print()
        self.adapter = WindowsPrinterAdapter(self.api, FakeWin32Con)

    def test_lists_driver_printers_and_marks_only_the_default(self):
        self.assertEqual(self.adapter.list_printers(), [PrinterSummary("Photo Printer", True)])

    def test_reports_driver_options_and_unknown_paper_geometry_as_null(self):
        self.assertEqual(
            self.adapter.get_capabilities("Photo Printer"),
            PrinterCapabilities(
                [
                    PaperSizeOption("119", "4 x 6", 101.6, 152.4),
                    PaperSizeOption("120", "Unknown size", None, None),
                ],
                [PrintOption("1", "Photo"), PrintOption("2", "Glossy")],
                [
                    PrintOption("resolution:300x300", "300 × 300 dpi"),
                    PrintOption("resolution:600x600", "600 × 600 dpi"),
                ],
                False,
                [ColorOwner.DRIVER],
            ),
        )
        self.assertEqual(self.api.assert_called_with, ("Photo Printer", "USB001"))

    def test_borderless_is_unavailable_without_a_previewable_expansion(self):
        xml = b"""\
            <psf:PrintCapabilities
                xmlns:psf="http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework"
                xmlns:psk="http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords">
              <psf:Feature name="psk:PageBorderless">
                <psf:Option name="psk:Borderless" />
                <psf:Option name="psk:None" />
              </psf:Feature>
            </psf:PrintCapabilities>
        """
        query_calls = []
        adapter = WindowsPrinterAdapter(
            self.api,
            FakeWin32Con,
            lambda printer_name, _devmode: query_calls.append(printer_name) or xml,
        )

        self.assertFalse(adapter.get_capabilities("Photo Printer").supports_borderless)
        self.assertEqual(query_calls, ["Photo Printer"])

    def test_reports_expansion_values_for_the_driver_default_paper_and_media(self):
        xml = b"""\
            <psf:PrintCapabilities
                xmlns:psf="http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework"
                xmlns:psk="http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords"
                xmlns:vendor="urn:printer-vendor">
              <psf:Feature name="psk:PageBorderless">
                <psf:Option name="psk:Borderless" />
                <psf:Option name="psk:None" />
              </psf:Feature>
              <psf:Feature name="vendor:BorderlessExpansion">
                <psf:Option name="vendor:Minimum">
                  <psf:Property name="psk:DisplayName"><psf:Value>Minimum</psf:Value></psf:Property>
                  <psf:ScoredProperty name="vendor:PhysicalAmount"><psf:Value>0.5 mm</psf:Value></psf:ScoredProperty>
                </psf:Option>
                <psf:Option name="vendor:Middle">
                  <psf:Property name="psk:DisplayName"><psf:Value>Middle</psf:Value></psf:Property>
                  <psf:ScoredProperty name="vendor:PhysicalAmount"><psf:Value>1 mm</psf:Value></psf:ScoredProperty>
                </psf:Option>
                <psf:Option name="vendor:Maximum">
                  <psf:Property name="psk:DisplayName"><psf:Value>Maximum</psf:Value></psf:Property>
                  <psf:ScoredProperty name="vendor:PhysicalAmount"><psf:Value>1.5 mm</psf:Value></psf:ScoredProperty>
                </psf:Option>
              </psf:Feature>
            </psf:PrintCapabilities>
        """
        adapter = WindowsPrinterAdapter(
            self.api,
            FakeWin32Con,
            lambda _, _devmode: xml,
            lambda _printer, devmode, _option_id: devmode,
        )

        capabilities = adapter.get_capabilities("Photo Printer")

        self.assertTrue(capabilities.supports_borderless)
        self.assertEqual(capabilities.borderless_paper_size_id, "119")
        self.assertEqual(capabilities.borderless_media_type_id, "1")
        self.assertEqual(
            [(option.label, option.amount_mm) for option in capabilities.borderless_expansions],
            [("Minimum", 0.5), ("Middle", 1.0), ("Maximum", 1.5)],
        )

    def test_reports_expansion_for_requested_paper_and_media_context(self):
        self.api.paper_sizes[1] = (1270, 1778)
        no_borderless_xml = b"""\
            <psf:PrintCapabilities
                xmlns:psf="http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework"
                xmlns:psk="http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords">
              <psf:Feature name="psk:PageBorderless"><psf:Option name="psk:None" /></psf:Feature>
            </psf:PrintCapabilities>
        """
        borderless_xml = b"""\
            <psf:PrintCapabilities
                xmlns:psf="http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework"
                xmlns:psk="http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords"
                xmlns:vendor="urn:printer-vendor">
              <psf:Feature name="psk:PageBorderless"><psf:Option name="psk:Borderless" /></psf:Feature>
              <psf:Feature name="vendor:BorderlessExpansion">
                <psf:Option name="vendor:Middle">
                  <psf:Property name="psk:DisplayName"><psf:Value>Middle</psf:Value></psf:Property>
                  <psf:ScoredProperty name="vendor:PhysicalAmount"><psf:Value>1 mm</psf:Value></psf:ScoredProperty>
                </psf:Option>
              </psf:Feature>
            </psf:PrintCapabilities>
        """
        query_contexts = []
        applied_contexts = []
        selected_fields = []

        def query(_printer_name, devmode):
            context = (devmode.PaperSize, devmode.MediaType)
            query_contexts.append(context)
            if context == (120, 2):
                selected_fields.append(devmode.Fields)
            return borderless_xml if context == (120, 2) else no_borderless_xml

        def apply(_printer_name, devmode, _option_id):
            applied_contexts.append((devmode.PaperSize, devmode.MediaType))
            return devmode

        adapter = WindowsPrinterAdapter(
            self.api,
            FakeWin32Con,
            query,
            apply,
        )

        default_capabilities = adapter.get_capabilities("Photo Printer")
        selected_capabilities = adapter.get_capabilities("Photo Printer", "120", "2")

        self.assertFalse(default_capabilities.supports_borderless)
        self.assertTrue(selected_capabilities.supports_borderless)
        self.assertEqual(selected_capabilities.borderless_paper_size_id, "120")
        self.assertEqual(selected_capabilities.borderless_media_type_id, "2")
        self.assertIn((120, 2), query_contexts)
        self.assertEqual(applied_contexts, [(120, 2)])
        self.assertEqual(selected_fields, [FakeWin32Con.DM_PAPERSIZE | FakeWin32Con.DM_MEDIATYPE])
        self.assertEqual(self.api.record["pDevMode"].PaperSize, 119)
        self.assertEqual(self.api.record["pDevMode"].MediaType, 1)

    def test_context_devmode_supports_driver_modes_that_cannot_be_copied(self):
        adapter = WindowsPrinterAdapter(self.api, FakeWin32Con)
        mode = UncopyableDevMode(PaperSize=119, MediaType=1, Fields=0)

        selected = adapter._context_devmode(mode, "120", "2")

        self.assertIs(selected, mode)
        self.assertEqual((selected.PaperSize, selected.MediaType), (120, 2))
        self.assertEqual(
            selected.Fields,
            FakeWin32Con.DM_PAPERSIZE | FakeWin32Con.DM_MEDIATYPE,
        )

    def test_devmode_conversion_uses_job_scope_for_multi_page_gdi_jobs(self):
        class NativeFunction:
            def __init__(self):
                self.calls = []

            def __call__(self, *args):
                self.calls.append(args)
                return 0

        native_conversion = NativeFunction()
        provider = ctypes.c_void_p(1)
        native_api = SimpleNamespace(PTConvertDevModeToPrintTicket=native_conversion)
        state = (
            ctypes,
            wintypes,
            SimpleNamespace(),
            native_api,
            SimpleNamespace(),
            1,
            provider,
        )
        stream = ctypes.c_void_p()

        with (
            patch("photomaster_print.printers.windows.os.name", "nt"),
            patch("photomaster_print.printers.windows._with_print_ticket_provider", return_value=state),
            patch("photomaster_print.printers.windows._devmode_buffer", return_value=b"mode"),
            patch("photomaster_print.printers.windows._new_stream", return_value=stream),
            patch("photomaster_print.printers.windows._stream_bytes", return_value=b"<ticket/>"),
            patch("photomaster_print.printers.windows._close_print_ticket_provider"),
        ):
            self.assertEqual(_devmode_to_print_ticket_xml("Photo Printer", object()), b"<ticket/>")

        self.assertEqual(native_conversion.calls[0][3], 2)

    def test_keeps_borderless_false_when_driver_reports_no_borderless_option(self):
        xml = b"""\
            <psf:PrintCapabilities
                xmlns:psf="http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework"
                xmlns:psk="http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords">
              <psf:Feature name="psk:PageBorderless">
                <psf:Option name="psk:None" />
              </psf:Feature>
            </psf:PrintCapabilities>
        """
        adapter = WindowsPrinterAdapter(self.api, FakeWin32Con, lambda _, _devmode: xml)

        self.assertFalse(adapter.get_capabilities("Photo Printer").supports_borderless)

    def test_keeps_borderless_false_when_print_ticket_capabilities_are_unavailable(self):
        adapter = WindowsPrinterAdapter(self.api, FakeWin32Con, lambda _, _devmode: None)

        self.assertFalse(adapter.get_capabilities("Photo Printer").supports_borderless)

    def test_high_speed_preserves_driver_default_when_unsupported(self):
        capabilities = self.adapter.get_capabilities("Photo Printer")
        settings = self.adapter.get_settings("Photo Printer")

        self.assertIsNone(capabilities.high_speed)
        self.assertIsNone(settings.high_speed)

    def test_reports_high_speed_only_for_explicit_driver_setting_and_default(self):
        capabilities_xml = b"""\
            <psf:PrintCapabilities
                xmlns:psf="http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework"
                xmlns:psk="http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords"
                xmlns:vendor="urn:printer-vendor">
              <psf:Feature name="vendor:HighSpeedPrinting">
                <psf:Option name="vendor:On" />
                <psf:Option name="vendor:Off" />
              </psf:Feature>
            </psf:PrintCapabilities>
        """
        default_ticket_xml = b"""\
            <psf:PrintTicket
                xmlns:psf="http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework"
                xmlns:vendor="urn:printer-vendor">
              <psf:Feature name="vendor:HighSpeedPrinting">
                <psf:Option name="vendor:Off" />
              </psf:Feature>
            </psf:PrintTicket>
        """
        adapter = WindowsPrinterAdapter(
            self.api,
            FakeWin32Con,
            lambda _, _devmode: capabilities_xml,
            lambda _, devmode, _option_id: devmode,
            lambda _, devmode, _enabled: devmode,
        )

        with patch(
            "photomaster_print.printers.windows._devmode_to_print_ticket_xml",
            return_value=default_ticket_xml,
        ):
            capabilities = adapter.get_capabilities("Photo Printer", "119", "1")

        self.assertIsNotNone(capabilities.high_speed)
        self.assertFalse(capabilities.high_speed.default_enabled)
        self.assertTrue(capabilities.high_speed.enabled_option_id.startswith("pt:"))
        self.assertTrue(capabilities.high_speed.disabled_option_id.startswith("pt:"))
        self.assertEqual(
            capabilities.to_dict()["highSpeed"],
            {
                "enabledOptionId": capabilities.high_speed.enabled_option_id,
                "disabledOptionId": capabilities.high_speed.disabled_option_id,
                "defaultEnabled": False,
            },
        )

    def test_reports_and_applies_driver_color_modes_for_selected_paper_and_media(self):
        capabilities_xml = b"""\
            <psf:PrintCapabilities
                xmlns:psf="http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework"
                xmlns:psk="http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords">
              <psf:Feature name="psk:PageOutputColor">
                <psf:Option name="psk:Color" />
                <psf:Option name="psk:Grayscale" />
              </psf:Feature>
            </psf:PrintCapabilities>
        """
        default_ticket_xml = b"""\
            <psf:PrintTicket
                xmlns:psf="http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework"
                xmlns:psk="http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords">
              <psf:Feature name="psk:PageOutputColor">
                <psf:Option name="psk:Color" />
              </psf:Feature>
            </psf:PrintTicket>
        """
        applied = []

        def apply(printer_name, devmode, option_id):
            applied.append((printer_name, devmode.PaperSize, devmode.MediaType, option_id))
            return devmode

        adapter = WindowsPrinterAdapter(
            self.api,
            FakeWin32Con,
            lambda _printer, _devmode: capabilities_xml,
            color_mode_ticket_apply=apply,
        )
        with patch(
            "photomaster_print.printers.windows._devmode_to_print_ticket_xml",
            return_value=default_ticket_xml,
        ):
            capabilities = adapter.get_capabilities("Photo Printer", "120", "2")

        self.assertEqual(
            [(mode.semantic_label, mode.label) for mode in capabilities.color_mode.modes],
            [("Color", "Color"), ("Black and white", "Grayscale")],
        )
        self.assertEqual(
            capabilities.color_mode.default_mode_id,
            capabilities.color_mode.modes[0].id,
        )
        self.assertEqual(len(applied), 2)
        self.assertTrue(all(call[1:3] == (120, 2) for call in applied))
        self.assertEqual(self.api.record["pDevMode"].PaperSize, 119)
        self.assertEqual(self.api.record["pDevMode"].MediaType, 1)

    def test_reports_only_black_and_white_for_a_monochrome_only_driver(self):
        xml = b"""\
            <psf:PrintCapabilities
                xmlns:psf="http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework"
                xmlns:psk="http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords">
              <psf:Feature name="psk:PageOutputColor">
                <psf:Option name="psk:Monochrome" />
              </psf:Feature>
            </psf:PrintCapabilities>
        """
        adapter = WindowsPrinterAdapter(
            self.api,
            FakeWin32Con,
            lambda _printer, _devmode: xml,
            color_mode_ticket_apply=lambda _printer, devmode, _option_id: devmode,
        )

        capabilities = adapter.get_capabilities("Photo Printer", "119", "1")

        self.assertEqual(
            [mode.semantic_label for mode in capabilities.color_mode.modes],
            ["Black and white"],
        )

    def test_reads_driver_default_settings_without_inventing_paper_geometry(self):
        self.assertEqual(
            self.adapter.get_settings("Photo Printer"),
            replace(
                SETTINGS,
                paper_size_id="119",
                media_type_id="1",
                quality_id="resolution:300x300",
            ),
        )

    def test_reads_driver_settings_from_pywin32_paper_size_coordinates(self):
        self.api.paper_sizes = ({"x": 1016, "y": 1524}, {"x": 0, "y": 0})

        self.assertEqual(
            self.adapter.get_settings("Photo Printer"),
            replace(
                SETTINGS,
                paper_size_id="119",
                media_type_id="1",
                quality_id="resolution:300x300",
            ),
        )

    def test_reads_quality_options_from_pywin32_resolution_mappings(self):
        self.api.resolutions = (
            {"xdpi": 600, "ydpi": 600},
            {"xdpi": 1200, "ydpi": 1200},
        )
        self.assertEqual(
            self.adapter.get_capabilities("Photo Printer").quality_levels,
            [
                PrintOption("resolution:600x600", "600 × 600 dpi"),
                PrintOption("resolution:1200x1200", "1200 × 1200 dpi"),
            ],
        )

    def test_standard_high_are_only_labeled_when_reported(self):
        self.api.quality_levels = [-3, -4, 600]
        self.api.resolutions = []

        self.assertEqual(
            self.adapter.get_capabilities("Photo Printer").quality_levels,
            [
                PrintOption("-3", "-3", "Standard"),
                PrintOption("-4", "-4", "High Quality"),
                PrintOption("600", "600"),
            ],
        )

    def test_uses_the_driver_default_quality_when_resolution_enumeration_is_unavailable(self):
        self.api.resolutions = []
        self.api.record["pDevMode"].PrintQuality = -3
        self.api.record["pDevMode"].YResolution = 0

        capabilities = self.adapter.get_capabilities("Photo Printer")
        settings = self.adapter.get_settings("Photo Printer")

        self.assertEqual(capabilities.quality_levels, [PrintOption("-3", "Driver default")])
        self.assertEqual(settings.quality_id, "-3")

    def test_uses_the_driver_default_resolution_when_enumeration_is_unavailable(self):
        self.api.resolutions = []
        self.api.record["pDevMode"].PrintQuality = 300
        self.api.record["pDevMode"].YResolution = 600

        capabilities = self.adapter.get_capabilities("Photo Printer")
        settings = self.adapter.get_settings("Photo Printer")

        self.assertEqual(
            capabilities.quality_levels,
            [PrintOption("resolution:300x600", "300 × 600 dpi")],
        )
        self.assertEqual(settings.quality_id, "resolution:300x600")

    def test_rejects_an_uninstalled_printer(self):
        with self.assertRaises(AgentError) as raised:
            self.adapter.get_capabilities("Unknown")

        self.assertEqual(raised.exception.code, "PRINTER_NOT_FOUND")

    def test_apply_settings_keeps_app_settings_without_changing_system_defaults(self):
        self.adapter.apply_settings("Photo Printer", SETTINGS)

        self.assertEqual(self.adapter.get_settings("Photo Printer"), SETTINGS)


if __name__ == "__main__":
    unittest.main()
