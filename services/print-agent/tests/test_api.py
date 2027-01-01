import asyncio
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from urllib.parse import quote

from httpx import ASGITransport, AsyncClient
from fastapi.testclient import TestClient

from photomaster_print.errors import AgentError
from photomaster_print.models import (
    ColorOwner,
    ColorModeCapability,
    CropRect,
    FitMode,
    HighSpeedCapability,
    ImageMetadata,
    PaperSizeOption,
    PageMargins,
    PreviewResult,
    PrintJob,
    PrintJobStatus,
    PrintLogEntry,
    PrintPhoto,
    PrintOption,
    PrintSettings,
    PrinterCapabilities,
    PrinterSummary,
    RenderingIntent,
    SheetLayout,
)
from photomaster_print.models import OrientationMode
from photomaster_print.api.routes import _parse_settings


ORIGIN = "https://photomaster.example"
DEV_ORIGIN = "http://127.0.0.1:4319"
TOKEN_HEADER = "Authorization"
IMAGE = ImageMetadata(
    "image-123",
    "portrait.png",
    1200,
    1800,
    "RGB",
    8,
    None,
)
SETTINGS = PrintSettings(
    "Photo Lab / Office",
    "4x6",
    101.6,
    152.4,
    FitMode.FIT,
    "photo",
    "high",
    False,
    None,
    RenderingIntent.PERCEPTUAL,
    ColorOwner.DRIVER,
)
CAPABILITIES = PrinterCapabilities(
    [PaperSizeOption("4x6", "4 x 6", 101.6, 152.4)],
    [PrintOption("photo", "Photo Paper")],
    [PrintOption("high", "High")],
    False,
    [ColorOwner.DRIVER],
)
PREVIEW = PreviewResult(
    "data:image/png;base64,iVBORw0KGgo=",
    300,
    [],
    ["ICC soft proof was requested but not applied; color is managed by the printer driver."],
    "revision-1",
    False,
)
JOB = PrintJob("job id/2", PrintJobStatus.QUEUED, 0, True)


class FakeStateStore:
    def __init__(self):
        self.saved = []
        self.logs = [
            PrintLogEntry(
                "2026-01-01T00:00:00+00:00",
                "portrait.png",
                SETTINGS.printer_name,
                "4 x 6",
                None,
                PrintJobStatus.COMPLETED,
            )
        ]
        self.calls = []

    def get_settings(self, printer_name):
        self.calls.append(("get_settings", printer_name))
        return SETTINGS

    def save_settings(self, printer_name, settings):
        self.calls.append(("save_settings", printer_name))
        self.saved.append(settings)

    def list_print_logs(self):
        self.calls.append(("list_print_logs",))
        return self.logs


class FakePrinters:
    def __init__(self):
        self.calls = []
        self.saved = []
        self.capability_contexts = []
        self.capabilities = CAPABILITIES
        self.list_error = False

    def list_printers(self):
        if self.list_error:
            raise RuntimeError("private internal failure")
        self.calls.append(("list_printers",))
        return [PrinterSummary(SETTINGS.printer_name, True)]

    def get_capabilities(self, printer_name, paper_size_id=None, media_type_id=None):
        self.calls.append(("get_capabilities", printer_name))
        self.capability_contexts.append((paper_size_id, media_type_id))
        return self.capabilities

    def get_settings(self, printer_name):
        self.calls.append(("get_settings", printer_name))
        return SETTINGS

    def save_settings(self, printer_name, settings):
        self.calls.append(("save_settings", printer_name))
        self.saved.append(settings)


class FakeImages:
    def __init__(self):
        self.calls = []

    def open_uploaded_image(self, file_name, content):
        self.calls.append(("open_uploaded_image", file_name, content))
        return IMAGE

    def get_metadata(self, image_id):
        self.calls.append(("get_metadata", image_id))
        if image_id != IMAGE.id:
            raise AgentError("IMAGE_NOT_FOUND", "The selected image was not found.", 404)
        return IMAGE


class FakePreviews:
    def __init__(self):
        self.calls = []
        self.hard_margins_mm = None
        self.crop_aspect_ratio = None

    def resolve_settings_for_image(self, image_id, settings, crop=None, crop_aspect_ratio=None):
        return settings

    def resolve_settings_for_sheet(self, settings, sheet, photo_count):
        return settings

    def render(
        self,
        image_id,
        settings,
        soft_proof,
        crop=None,
        crop_aspect_ratio=None,
        hard_margins_mm=None,
    ):
        self.hard_margins_mm = hard_margins_mm
        self.crop_aspect_ratio = crop_aspect_ratio
        self.calls.append(("render", image_id, settings, soft_proof, crop))
        return PREVIEW

    def render_sheet(self, photos, settings, soft_proof, sheet, hard_margins_mm=None):
        self.hard_margins_mm = hard_margins_mm
        self.calls.append(("render_sheet", photos, settings, soft_proof, sheet))
        return PREVIEW


class FakeJobs:
    def __init__(self):
        self.calls = []
        self.crop_aspect_ratio = None
        self.settings = None

    def create(self, image_id, settings, crop=None, photos=None, sheet=None, crop_aspect_ratio=None):
        self.crop_aspect_ratio = crop_aspect_ratio
        self.settings = settings
        self.calls.append(("create", image_id, settings, crop, photos, sheet))
        return JOB

    def get(self, job_id):
        self.calls.append(("get", job_id))
        return JOB

    def cancel(self, job_id):
        self.calls.append(("cancel", job_id))
        return JOB

    def list_queue(self):
        self.calls.append(("list_queue",))
        return [JOB]

    def pause(self, job_id):
        self.calls.append(("pause", job_id))
        return JOB

    def resume(self, job_id):
        self.calls.append(("resume", job_id))
        return JOB


class FakeApplication:
    def __init__(self):
        self.state_store = FakeStateStore()
        self.printers = FakePrinters()
        self.images = FakeImages()
        self.previews = FakePreviews()
        self.jobs = FakeJobs()

    def service_calls(self):
        return (
            self.state_store.calls
            + self.printers.calls
            + self.images.calls
            + self.previews.calls
            + self.jobs.calls
        )


class FixedConnectionToken:
    def __init__(self, configured):
        self.configured = configured

    def validate(self, candidate):
        return isinstance(candidate, str) and candidate == self.configured


class PrintApiTests(unittest.TestCase):
    def setUp(self):
        self.application = FakeApplication()
        self.token = "configured-agent-token-" + ("a" * 32)
        self.connection_token = FixedConnectionToken(self.token)
        from photomaster_print.api.app import create_app

        self.app = create_app(self.application, self.connection_token)
        self.client = TestClient(self.app, raise_server_exceptions=False)
        self.headers = {"Origin": ORIGIN, TOKEN_HEADER: f"Bearer {self.token}"}

    def test_session_exchange_route_is_removed(self):
        response = self.client.post(
            "/api/session/exchange",
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 404)

    def test_settings_accept_only_supported_orientation_modes(self):
        payload = SETTINGS.to_dict()
        payload["orientationMode"] = "auto"

        self.assertEqual(_parse_settings(payload).orientation_mode, OrientationMode.AUTO)

        payload["orientationMode"] = "sideways"
        with self.assertRaises(AgentError) as raised:
            _parse_settings(payload)
        self.assertEqual(raised.exception.code, "INVALID_PRINT_SETTINGS")

    def test_job_route_rejects_copy_counts_outside_one_through_ninety_nine(self):
        for copies in (0, 100, 1.5, True, "2"):
            with self.subTest(copies=copies):
                settings = SETTINGS.to_dict()
                settings["copies"] = copies

                response = self.client.post(
                    "/api/print/jobs",
                    headers=self.headers,
                    json={"imageId": IMAGE.id, "settings": settings},
                )

                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json()["error"]["code"],
                    "INVALID_PRINT_SETTINGS",
                )
        self.assertFalse(any(call[0] == "create" for call in self.application.jobs.calls))

    def test_job_route_defaults_copies_and_accepts_the_maximum_count(self):
        response = self.client.post(
            "/api/print/jobs",
            headers=self.headers,
            json={"imageId": IMAGE.id, "settings": SETTINGS.to_dict()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(getattr(self.application.jobs.settings, "copies", None), 1)

        settings = SETTINGS.to_dict()
        settings["copies"] = 99
        response = self.client.post(
            "/api/print/jobs",
            headers=self.headers,
            json={"imageId": IMAGE.id, "settings": settings},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.application.jobs.settings.copies, 99)

    def test_queue_route_lists_owned_jobs_and_routes_state_controls(self):
        queue = self.client.get("/api/print/queue", headers=self.headers)
        paused = self.client.post(
            f"/api/print/jobs/{JOB.id}/pause",
            headers=self.headers,
        )
        resumed = self.client.post(
            f"/api/print/jobs/{JOB.id}/resume",
            headers=self.headers,
        )

        self.assertEqual(queue.status_code, 200)
        self.assertEqual(queue.json(), [JOB.to_dict()])
        self.assertEqual(paused.status_code, 200)
        self.assertEqual(resumed.status_code, 200)
        self.assertIn(("list_queue",), self.application.jobs.calls)
        self.assertIn(("pause", JOB.id), self.application.jobs.calls)
        self.assertIn(("resume", JOB.id), self.application.jobs.calls)

    def test_health_and_image_metadata_routes_never_disclose_local_paths(self):
        health = self.client.get("/api/health", headers=self.headers)
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})
        self.assertEqual(health.headers["Access-Control-Allow-Origin"], ORIGIN)
        self.assertEqual(health.headers["Vary"], "Origin")

        metadata = self.client.get(f"/api/images/{IMAGE.id}", headers=self.headers)
        self.assertEqual(
            metadata.json(),
            {
                "id": IMAGE.id,
                "fileName": "portrait.png",
                "widthPx": 1200,
                "heightPx": 1800,
                "colorMode": "RGB",
                "bitDepth": 8,
                "embeddedProfileName": None,
            },
        )
        self.assertNotIn("C:/private", metadata.text)
        self.assertNotIn(self.token, metadata.text)

    def test_browser_image_upload_returns_only_the_image_id(self):
        response = self.client.post(
            "/api/images",
            headers={
                **self.headers,
                "Content-Type": "application/octet-stream",
                "X-Photo-Filename": "portrait%20photo.png",
            },
            content=b"synthetic-image-bytes",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"id": IMAGE.id})
        self.assertEqual(
            self.application.images.calls,
            [("open_uploaded_image", "portrait photo.png", b"synthetic-image-bytes")],
        )
        self.assertNotIn(self.token, response.text)

    def test_native_file_picker_route_is_removed(self):
        response = self.client.post("/api/dialogs/open-image", headers=self.headers)
        self.assertEqual(response.status_code, 404)

    def test_preview_uses_exact_payload_and_never_claims_soft_proof(self):
        response = self.client.post(
            f"/api/images/{IMAGE.id}/preview",
            headers=self.headers,
            json={"settings": SETTINGS.to_dict(), "softProof": True},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), PREVIEW.to_dict())
        self.assertFalse(response.json()["softProofApplied"])
        self.assertIn("not applied", response.json()["warnings"][0])
        self.assertEqual(self.application.previews.calls[0][3], True)
        self.assertIsNone(self.application.previews.calls[0][4])
        self.assertNotIn(self.token, response.text)

    def test_preview_rejects_negative_and_page_consuming_margins(self):
        for margins in (
            {"topMm": -1, "rightMm": 0, "bottomMm": 0, "leftMm": 0},
            {"topMm": 0, "rightMm": 60, "bottomMm": 0, "leftMm": 50},
        ):
            with self.subTest(margins=margins):
                response = self.client.post(
                    f"/api/images/{IMAGE.id}/preview",
                    headers=self.headers,
                    json={
                        "settings": {**SETTINGS.to_dict(), "margins": margins},
                        "softProof": False,
                    },
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], "INVALID_PRINT_SETTINGS")

    def test_preview_accepts_positive_crop_aspect_ratio(self):
        response = self.client.post(
            f"/api/images/{IMAGE.id}/preview",
            headers=self.headers,
            json={
                "settings": SETTINGS.to_dict(),
                "softProof": False,
                "cropAspectRatio": 1.5,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.application.previews.crop_aspect_ratio, 1.5)

    def test_preview_rejects_nonpositive_crop_aspect_ratio(self):
        response = self.client.post(
            f"/api/images/{IMAGE.id}/preview",
            headers=self.headers,
            json={
                "settings": SETTINGS.to_dict(),
                "softProof": False,
                "cropAspectRatio": 0,
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "INVALID_CROP")

    def test_job_route_forwards_crop_aspect_ratio(self):
        response = self.client.post(
            "/api/print/jobs",
            headers=self.headers,
            json={
                "imageId": IMAGE.id,
                "settings": SETTINGS.to_dict(),
                "cropAspectRatio": 1.5,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.application.jobs.crop_aspect_ratio, 1.5)

    def test_preview_passes_driver_hard_margins_to_renderer(self):
        measured = PageMargins(top_mm=1, right_mm=2, bottom_mm=3, left_mm=4)
        self.application.jobs.get_hard_margins = lambda _settings: measured

        response = self.client.post(
            f"/api/images/{IMAGE.id}/preview",
            headers=self.headers,
            json={"settings": SETTINGS.to_dict(), "softProof": False},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.application.previews.hard_margins_mm, measured)

    def test_preview_defaults_omitted_margins_for_older_ui_clients(self):
        settings = SETTINGS.to_dict()
        settings.pop("margins")

        response = self.client.post(
            f"/api/images/{IMAGE.id}/preview",
            headers=self.headers,
            json={"settings": settings, "softProof": False},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.application.previews.calls[0][2].margins, PageMargins())

    def test_high_speed_override_is_carried_through_preview_and_job_settings(self):
        settings = SETTINGS.to_dict()
        settings["highSpeed"] = True
        self.application.printers.capabilities = replace(
            CAPABILITIES,
            high_speed=HighSpeedCapability("high-speed-on", "high-speed-off", False),
        )

        preview = self.client.post(
            f"/api/images/{IMAGE.id}/preview",
            headers=self.headers,
            json={"settings": settings, "softProof": False},
        )
        job = self.client.post(
            "/api/print/jobs",
            headers=self.headers,
            json={"imageId": IMAGE.id, "settings": settings},
        )

        self.assertEqual(preview.status_code, 200)
        self.assertEqual(job.status_code, 200)
        self.assertTrue(self.application.previews.calls[0][2].high_speed)
        self.assertTrue(self.application.jobs.calls[0][2].high_speed)

    def test_color_mode_is_carried_through_preview_and_job_settings(self):
        settings = {**SETTINGS.to_dict(), "colorModeId": "driver-monochrome"}
        self.application.printers.capabilities = replace(
            CAPABILITIES,
            color_mode=ColorModeCapability(
                [
                    PrintOption("driver-color", "Color", "Color"),
                    PrintOption("driver-monochrome", "Monochrome", "Black and white"),
                ],
                "driver-color",
            ),
        )

        preview = self.client.post(
            f"/api/images/{IMAGE.id}/preview",
            headers=self.headers,
            json={"settings": settings, "softProof": False},
        )
        job = self.client.post(
            "/api/print/jobs",
            headers=self.headers,
            json={"imageId": IMAGE.id, "settings": settings},
        )

        self.assertEqual(preview.status_code, 200)
        self.assertEqual(job.status_code, 200)
        self.assertEqual(self.application.previews.calls[0][2].color_mode_id, "driver-monochrome")
        self.assertEqual(self.application.jobs.calls[0][2].color_mode_id, "driver-monochrome")

    def test_preview_rejects_unsupported_color_mode_before_render(self):
        settings = {**SETTINGS.to_dict(), "colorModeId": "driver-monochrome"}

        response = self.client.post(
            f"/api/images/{IMAGE.id}/preview",
            headers=self.headers,
            json={"settings": settings, "softProof": False},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "UNSUPPORTED_PRINT_SETTINGS")
        self.assertEqual(self.application.previews.calls, [])

    def test_single_preview_rejects_unsupported_high_speed_before_render(self):
        settings = SETTINGS.to_dict()
        settings["highSpeed"] = True

        response = self.client.post(
            f"/api/images/{IMAGE.id}/preview",
            headers=self.headers,
            json={"settings": settings, "softProof": False},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "UNSUPPORTED_PRINT_SETTINGS")
        self.assertEqual(self.application.previews.calls, [])
        self.assertEqual(
            self.application.printers.capability_contexts,
            [(SETTINGS.paper_size_id, SETTINGS.media_type_id)],
        )

    def test_sheet_preview_rejects_unsupported_high_speed_before_render(self):
        settings = SETTINGS.to_dict()
        settings["highSpeed"] = True

        response = self.client.post(
            f"/api/images/{IMAGE.id}/preview",
            headers=self.headers,
            json={
                "settings": settings,
                "softProof": False,
                "photos": [{"imageId": IMAGE.id}],
                "sheet": {"photoSizeId": "35x45"},
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "UNSUPPORTED_PRINT_SETTINGS")
        self.assertEqual(self.application.previews.calls, [])
        self.assertEqual(
            self.application.printers.capability_contexts,
            [(SETTINGS.paper_size_id, SETTINGS.media_type_id)],
        )

    def test_preview_and_job_routes_forward_the_crop_rectangle(self):
        crop = {"x": 20, "y": 30, "width": 600, "height": 900}
        preview = self.client.post(
            f"/api/images/{IMAGE.id}/preview",
            headers=self.headers,
            json={"settings": SETTINGS.to_dict(), "softProof": False, "crop": crop},
        )
        job = self.client.post(
            "/api/print/jobs",
            headers=self.headers,
            json={"imageId": IMAGE.id, "settings": SETTINGS.to_dict(), "crop": crop},
        )

        self.assertEqual(preview.status_code, 200)
        self.assertEqual(job.status_code, 200)
        expected = CropRect(20, 30, 600, 900)
        self.assertEqual(self.application.previews.calls[0][4], expected)
        self.assertEqual(self.application.jobs.calls[0][3], expected)

    def test_photo_sizes_and_n_up_preview_and_job_contracts(self):
        sizes = self.client.get("/api/photo-sizes", headers=self.headers)
        photos = [
            {"imageId": "first", "crop": {"x": 1, "y": 2, "width": 30, "height": 40}},
            {"imageId": "second"},
        ]
        sheet = {"photoSizeId": "35x45", "photosPerPage": 4}
        preview = self.client.post(
            f"/api/images/{IMAGE.id}/preview",
            headers=self.headers,
            json={
                "settings": SETTINGS.to_dict(),
                "softProof": False,
                "photos": photos,
                "sheet": sheet,
            },
        )
        job = self.client.post(
            "/api/print/jobs",
            headers=self.headers,
            json={"settings": SETTINGS.to_dict(), "photos": photos, "sheet": sheet},
        )

        self.assertEqual(sizes.status_code, 200)
        self.assertEqual([item["id"] for item in sizes.json()], ["35x45", "50x70", "33x48", "51x51", "2x2"])
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(job.status_code, 200)
        expected_photos = [
            PrintPhoto("first", CropRect(1, 2, 30, 40)),
            PrintPhoto("second"),
        ]
        self.assertEqual(
            self.application.previews.calls[0],
            ("render_sheet", expected_photos, SETTINGS, False, SheetLayout("35x45", 4)),
        )
        self.assertEqual(
            self.application.jobs.calls[0],
            ("create", "first", SETTINGS, None, expected_photos, SheetLayout("35x45", 4)),
        )

    def test_printer_routes_encode_names_and_save_settings_with_empty_204(self):
        printers = self.client.get("/api/printers", headers=self.headers)
        self.assertEqual(printers.json(), [{"name": SETTINGS.printer_name, "isDefault": True}])

        encoded_name = quote(SETTINGS.printer_name, safe="")
        capabilities = self.client.get(
            f"/api/printers/{encoded_name}/capabilities",
            headers=self.headers,
        )
        self.assertEqual(capabilities.json(), CAPABILITIES.to_dict())
        current = self.client.get(
            f"/api/printers/{encoded_name}/settings",
            headers=self.headers,
        )
        self.assertEqual(current.json(), SETTINGS.to_dict())
        updated = self.client.put(
            f"/api/printers/{encoded_name}/settings",
            headers=self.headers,
            json=SETTINGS.to_dict(),
        )
        self.assertEqual(updated.status_code, 204)
        self.assertEqual(updated.content, b"")
        self.assertIn(("get_capabilities", SETTINGS.printer_name), self.application.printers.calls)
        self.assertIn(("save_settings", SETTINGS.printer_name), self.application.printers.calls)

    def test_capabilities_route_passes_selected_paper_and_media_context(self):
        encoded_name = quote(SETTINGS.printer_name, safe="")

        response = self.client.get(
            f"/api/printers/{encoded_name}/capabilities?paperSizeId=4x6&mediaTypeId=photo",
            headers=self.headers,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.application.printers.capability_contexts[-1],
            ("4x6", "photo"),
        )

    def test_capabilities_route_rejects_partial_context_without_calling_service(self):
        before = list(self.application.service_calls())

        response = self.client.get(
            "/api/printers/Photo%20Lab%20%2F%20Office/capabilities?paperSizeId=4x6",
            headers=self.headers,
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "INVALID_CAPABILITY_CONTEXT")
        self.assertEqual(before, self.application.service_calls())

    def test_printer_settings_route_parses_reported_borderless_expansion(self):
        settings = {
            **SETTINGS.to_dict(),
            "borderless": True,
            "borderlessExpansionId": "driver-option",
            "borderlessExpansionMm": 1.25,
        }

        response = self.client.put(
            "/api/printers/Photo%20Lab%20%2F%20Office/settings",
            headers=self.headers,
            json=settings,
        )

        self.assertEqual(response.status_code, 204)
        parsed = self.application.printers.saved[-1]
        self.assertTrue(parsed.borderless)
        self.assertEqual(parsed.borderless_expansion_id, "driver-option")
        self.assertEqual(parsed.borderless_expansion_mm, 1.25)

    def test_malformed_settings_and_job_bodies_are_structured_and_do_not_call_services(self):
        before = list(self.application.service_calls())
        bad_settings = self.client.put(
            "/api/printers/Photo%20Lab/settings",
            headers=self.headers,
            json={"printerName": "Photo Lab"},
        )
        bad_job = self.client.post(
            "/api/print/jobs",
            headers=self.headers,
            content="{",
        )
        self.assertEqual(bad_settings.status_code, 400)
        self.assertEqual(bad_job.status_code, 400)
        self.assertEqual(set(bad_settings.json()), {"error"})
        self.assertEqual(set(bad_job.json()), {"error"})
        self.assertEqual(before, self.application.service_calls())

    def test_profile_and_preset_reads_are_empty_and_writes_are_not_implemented(self):
        for path in ("/api/profiles", "/api/presets"):
            response = self.client.get(path, headers=self.headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), [])

        profile = self.client.post(
            "/api/profiles",
            headers=self.headers,
            files={"file": ("profile.icc", b"private profile bytes")},
        )
        preset = self.client.post(
            "/api/presets",
            headers=self.headers,
            json={"name": "Local", "settings": SETTINGS.to_dict()},
        )
        for response in (profile, preset):
            self.assertEqual(response.status_code, 501)
            self.assertEqual(set(response.json()), {"error"})
            self.assertEqual(set(response.json()["error"]), {"code", "message"})
            self.assertNotIn("private profile bytes", response.text)
            self.assertNotIn(self.token, response.text)

    def test_job_routes_encode_ids_and_return_page_shapes(self):
        created = self.client.post(
            "/api/print/jobs",
            headers=self.headers,
            json={"imageId": IMAGE.id, "settings": SETTINGS.to_dict()},
        )
        self.assertEqual(created.status_code, 200)
        self.assertEqual(created.json(), JOB.to_dict())
        job_id = quote(JOB.id, safe="")
        fetched = self.client.get(f"/api/print/jobs/{job_id}", headers=self.headers)
        cancelled = self.client.post(
            f"/api/print/jobs/{job_id}/cancel",
            headers=self.headers,
        )
        self.assertEqual(fetched.json(), JOB.to_dict())
        self.assertEqual(cancelled.json(), JOB.to_dict())
        self.assertIn(("get", JOB.id), self.application.jobs.calls)
        self.assertIn(("cancel", JOB.id), self.application.jobs.calls)

    def test_print_logs_are_serialized_without_source_paths(self):
        response = self.client.get("/api/logs/prints", headers=self.headers)
        self.assertEqual(
            response.json(),
            [
                {
                    "timestamp": "2026-01-01T00:00:00+00:00",
                    "imageFileName": "portrait.png",
                    "printerName": SETTINGS.printer_name,
                    "paperName": "4 x 6",
                    "profileName": None,
                    "jobStatus": "completed",
                }
            ],
        )
        self.assertNotIn("C:/private", response.text)

    def test_all_protected_routes_reject_missing_or_invalid_tokens(self):
        for headers in (
            {"Origin": ORIGIN},
            {"Origin": ORIGIN, TOKEN_HEADER: "Bearer invalid-token"},
            {"Origin": ORIGIN, "X-Connection-Token": self.token},
        ):
            response = self.client.get("/api/printers", headers=headers)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json()["error"]["code"], "CONNECTION_TOKEN_INVALID")
            self.assertEqual(response.headers["Access-Control-Allow-Origin"], ORIGIN)
            self.assertEqual(response.headers["Vary"], "Origin")

        self.assertEqual(self.application.printers.calls, [])

    def test_internal_error_response_is_structured_and_cors_readable(self):
        self.application.printers.list_error = True
        client = TestClient(self.app, raise_server_exceptions=False)
        response = client.get("/api/printers", headers=self.headers)
        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json(),
            {
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "The local Print Agent could not complete the request.",
                }
            },
        )
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], ORIGIN)
        self.assertEqual(response.headers["Vary"], "Origin")
        self.assertNotIn("private internal failure", response.text)

    def test_all_protected_routes_reject_missing_or_wrong_origin_before_services(self):
        for headers in (
            {TOKEN_HEADER: f"Bearer {self.token}"},
            {"Origin": "https://photomaster.example.evil", TOKEN_HEADER: f"Bearer {self.token}"},
            {"Origin": "*", TOKEN_HEADER: f"Bearer {self.token}"},
        ):
            response = self.client.get("/api/printers", headers=headers)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["error"]["code"], "ORIGIN_NOT_ALLOWED")
            self.assertNotIn("Access-Control-Allow-Origin", response.headers)
            self.assertNotIn("Vary", response.headers)
        self.assertEqual(self.application.printers.calls, [])

    def test_preflight_returns_exact_metadata_and_never_calls_application_services(self):
        before = list(self.application.service_calls())
        response = self.client.options(
            "/api/print/jobs",
            headers={
                "Origin": ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type, authorization, x-photo-filename",
            },
        )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], ORIGIN)
        self.assertEqual(response.headers["Vary"], "Origin")
        self.assertEqual(
            set(response.headers["Access-Control-Allow-Methods"].split(", ")),
            {"GET", "POST", "PUT"},
        )
        self.assertEqual(
            {value.lower() for value in response.headers["Access-Control-Allow-Headers"].split(", ")},
            {"content-type", "authorization", "x-photo-filename"},
        )
        self.assertNotIn("Access-Control-Allow-Credentials", response.headers)
        self.assertEqual(before, self.application.service_calls())

    def test_invalid_preflight_origin_method_or_headers_are_rejected_without_services(self):
        cases = (
            {"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
            {"Origin": ORIGIN, "Access-Control-Request-Method": "DELETE"},
            {
                "Origin": ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "x-session-token, authorization",
            },
            {
                "Origin": ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type, ,x-session-token",
            },
            {"Origin": ORIGIN},
        )
        for headers in cases:
            response = self.client.options("/api/printers", headers=headers)
            self.assertEqual(response.status_code, 403)
            self.assertNotIn("Access-Control-Allow-Origin", response.headers)
        self.assertEqual(self.application.service_calls(), [])


class DevelopmentOriginApiTests(unittest.TestCase):
    def test_dev_origin_is_exactly_configured_for_cors_and_direct_auth(self):
        from photomaster_print.api.app import create_app

        application = FakeApplication()
        token = "configured-agent-token-" + ("b" * 32)
        client = TestClient(
            create_app(
                application,
                FixedConnectionToken(token),
                allowed_origin=DEV_ORIGIN,
            ),
            raise_server_exceptions=False,
        )

        connected = client.get(
            "/api/health",
            headers={"Origin": DEV_ORIGIN, TOKEN_HEADER: f"Bearer {token}"},
        )
        preflight = client.options(
            "/api/health",
            headers={
                "Origin": DEV_ORIGIN,
                "Access-Control-Request-Method": "GET",
            },
        )
        rejected_production_origin = client.get(
            "/api/health",
            headers={"Origin": ORIGIN, TOKEN_HEADER: f"Bearer {token}"},
        )

        self.assertEqual(connected.status_code, 200)
        self.assertEqual(connected.headers["Access-Control-Allow-Origin"], DEV_ORIGIN)
        self.assertEqual(preflight.status_code, 204)
        self.assertEqual(preflight.headers["Access-Control-Allow-Origin"], DEV_ORIGIN)
        self.assertEqual(rejected_production_origin.status_code, 403)


class PrintApiConcurrencyTests(unittest.TestCase):
    def test_blocked_preview_does_not_block_independent_health_request(self):
        asyncio.run(self._assert_blocked_preview_does_not_block_health())

    async def _assert_blocked_preview_does_not_block_health(self):
        application = FakeApplication()
        preview_started = threading.Event()
        release_preview = threading.Event()

        class BlockingPreviews:
            def resolve_settings_for_image(
                self,
                image_id,
                settings,
                crop=None,
                crop_aspect_ratio=None,
            ):
                return settings

            def render(
                self,
                image_id,
                settings,
                soft_proof,
                crop=None,
                crop_aspect_ratio=None,
            ):
                preview_started.set()
                release_preview.wait()
                return PREVIEW

        application.previews = BlockingPreviews()
        token = "configured-agent-token-" + ("c" * 32)
        from photomaster_print.api.app import create_app

        app = create_app(application, FixedConnectionToken(token))

        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client:
            headers = {"Origin": ORIGIN, TOKEN_HEADER: f"Bearer {token}"}
            release_timer = threading.Timer(0.5, release_preview.set)
            release_timer.daemon = True
            release_timer.start()
            preview_task = asyncio.create_task(
                client.post(
                    f"/api/images/{IMAGE.id}/preview",
                    headers=headers,
                    json={"settings": SETTINGS.to_dict(), "softProof": False},
                )
            )
            try:
                self.assertTrue(await asyncio.to_thread(preview_started.wait, 1))
                health = await client.get("/api/health", headers=headers)
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.json(), {"status": "ok"})
                self.assertFalse(
                    release_preview.is_set(),
                    "health completed only after the blocking preview was released",
                )
                preview = await preview_task
                self.assertEqual(preview.status_code, 200)
                self.assertEqual(preview.json(), PREVIEW.to_dict())
            finally:
                release_preview.set()
                release_timer.cancel()
                if not preview_task.done():
                    await preview_task


if __name__ == "__main__":
    unittest.main()
