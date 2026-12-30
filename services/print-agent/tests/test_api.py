import asyncio
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

from httpx import ASGITransport, AsyncClient
from fastapi.testclient import TestClient

from photomaster_print.errors import AgentError
from photomaster_print.models import (
    ColorOwner,
    FitMode,
    ImageMetadata,
    PaperSizeOption,
    PreviewResult,
    PrintJob,
    PrintJobStatus,
    PrintLogEntry,
    PrintOption,
    PrintSettings,
    PrinterCapabilities,
    PrinterSummary,
    RenderingIntent,
)
from photomaster_print.security import HandoffStore


ORIGIN = "https://photomaster.example"
TOKEN_HEADER = "X-Session-Token"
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
        self.list_error = False

    def list_printers(self):
        if self.list_error:
            raise RuntimeError("private internal failure")
        self.calls.append(("list_printers",))
        return [PrinterSummary(SETTINGS.printer_name, True)]

    def get_capabilities(self, printer_name):
        self.calls.append(("get_capabilities", printer_name))
        return CAPABILITIES

    def get_settings(self, printer_name):
        self.calls.append(("get_settings", printer_name))
        return SETTINGS

    def save_settings(self, printer_name, settings):
        self.calls.append(("save_settings", printer_name))


class FakeImages:
    def __init__(self):
        self.calls = []

    def open_image(self, path):
        self.calls.append(("open_image", path))
        return IMAGE

    def get_metadata(self, image_id):
        self.calls.append(("get_metadata", image_id))
        if image_id != IMAGE.id:
            raise AgentError("IMAGE_NOT_FOUND", "The selected image was not found.", 404)
        return IMAGE


class FakePreviews:
    def __init__(self):
        self.calls = []

    def render(self, image_id, settings, soft_proof):
        self.calls.append(("render", image_id, settings, soft_proof))
        return PREVIEW


class FakeJobs:
    def __init__(self):
        self.calls = []

    def create(self, image_id, settings):
        self.calls.append(("create", image_id, settings))
        return JOB

    def get(self, job_id):
        self.calls.append(("get", job_id))
        return JOB

    def cancel(self, job_id):
        self.calls.append(("cancel", job_id))
        return JOB


class FakeFileDialog:
    def __init__(self, selection=None):
        self.selection = selection
        self.calls = 0

    def open_image(self):
        self.calls += 1
        return self.selection


class FakeApplication:
    def __init__(self, selection=None):
        self.state_store = FakeStateStore()
        self.printers = FakePrinters()
        self.images = FakeImages()
        self.previews = FakePreviews()
        self.jobs = FakeJobs()
        self.file_dialog = FakeFileDialog(selection)

    def service_calls(self):
        return (
            self.state_store.calls
            + self.printers.calls
            + self.images.calls
            + self.previews.calls
            + self.jobs.calls
            + [("dialog",)] * self.file_dialog.calls
        )


class PrintApiTests(unittest.TestCase):
    def setUp(self):
        self.application = FakeApplication(Path("C:/private/photo.png"))
        self.handoffs = HandoffStore()
        self.ticket = self.handoffs.create(time.time())
        from photomaster_print.api.app import create_app

        self.app = create_app(self.application, self.handoffs)
        self.client = TestClient(self.app)
        exchanged = self.client.post(
            "/api/session/exchange",
            headers={"Origin": ORIGIN},
            json={"handoff": self.ticket},
        )
        self.assertEqual(exchanged.status_code, 200)
        self.token = exchanged.json()["sessionToken"]
        self.headers = {"Origin": ORIGIN, TOKEN_HEADER: self.token}

    def test_exchange_returns_only_session_fields_and_requires_exact_origin(self):
        ticket = self.handoffs.create(time.time())
        response = self.client.post(
            "/api/session/exchange",
            headers={"Origin": ORIGIN},
            json={"handoff": ticket},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"sessionToken", "expiresAt"})
        self.assertNotIn(ticket, response.text)

        for origin in (None, "https://sub.photomaster.example", "https://attacker.example", "*"):
            headers = {} if origin is None else {"Origin": origin}
            response = self.client.post(
                "/api/session/exchange",
                headers=headers,
                json={"handoff": self.handoffs.create(time.time())},
            )
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["error"]["code"], "ORIGIN_NOT_ALLOWED")
            self.assertNotIn("sessionToken", response.text)

    def test_exchange_rejects_malformed_bodies_with_structured_errors(self):
        for body in ("{", "[]", '{"handoff": 7}', '{"other":"value"}'):
            response = self.client.post(
                "/api/session/exchange",
                headers={"Origin": ORIGIN, "Content-Type": "application/json"},
                content=body,
            )
            self.assertEqual(response.status_code, 400)
            self.assertEqual(set(response.json()), {"error"})
            self.assertEqual(set(response.json()["error"]), {"code", "message"})
            self.assertEqual(response.json()["error"]["code"], "INVALID_REQUEST_BODY")

    def test_empty_handoff_is_rejected_as_an_invalid_ticket(self):
        response = self.client.post(
            "/api/session/exchange",
            headers={"Origin": ORIGIN},
            json={"handoff": ""},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "HANDOFF_INVALID")
        self.assertNotIn("sessionToken", response.text)

    def test_health_and_image_routes_match_page_contract_without_local_paths(self):
        health = self.client.get("/api/health", headers=self.headers)
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})
        self.assertEqual(health.headers["Access-Control-Allow-Origin"], ORIGIN)
        self.assertEqual(health.headers["Vary"], "Origin")

        selected = self.client.post("/api/dialogs/open-image", headers=self.headers)
        self.assertEqual(selected.status_code, 200)
        self.assertEqual(selected.json(), {"id": IMAGE.id})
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
        self.assertNotIn("C:/private", selected.text + metadata.text)
        self.assertNotIn(self.token, selected.text + metadata.text)

    def test_open_image_cancellation_returns_empty_204(self):
        self.application.file_dialog.selection = None
        response = self.client.post("/api/dialogs/open-image", headers=self.headers)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")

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
        self.assertNotIn(self.token, response.text)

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
            {"Origin": ORIGIN, TOKEN_HEADER: "invalid-token"},
        ):
            response = self.client.get("/api/printers", headers=headers)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json()["error"]["code"], "SESSION_INVALID")
            self.assertEqual(response.headers["Access-Control-Allow-Origin"], ORIGIN)
            self.assertEqual(response.headers["Vary"], "Origin")

        future = time.time() + 30 * 60 + 1
        with patch("photomaster_print.api.app.time.time", return_value=future):
            response = self.client.get("/api/printers", headers=self.headers)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "SESSION_INVALID")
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
            {TOKEN_HEADER: self.token},
            {"Origin": "https://photomaster.example.evil", TOKEN_HEADER: self.token},
            {"Origin": "*", TOKEN_HEADER: self.token},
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
                "Access-Control-Request-Headers": "content-type, x-session-token",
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
            {"content-type", "x-session-token"},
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


class PrintApiConcurrencyTests(unittest.TestCase):
    def test_blocked_preview_does_not_block_independent_health_request(self):
        asyncio.run(self._assert_blocked_preview_does_not_block_health())

    async def _assert_blocked_preview_does_not_block_health(self):
        application = FakeApplication(Path("C:/private/photo.png"))
        preview_started = threading.Event()
        release_preview = threading.Event()

        class BlockingPreviews:
            def render(self, image_id, settings, soft_proof):
                preview_started.set()
                release_preview.wait()
                return PREVIEW

        application.previews = BlockingPreviews()
        handoffs = HandoffStore()
        ticket = handoffs.create(time.time())
        from photomaster_print.api.app import create_app

        app = create_app(application, handoffs)

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            exchanged = await client.post(
                "/api/session/exchange",
                headers={"Origin": ORIGIN},
                json={"handoff": ticket},
            )
            headers = {
                "Origin": ORIGIN,
                TOKEN_HEADER: exchanged.json()["sessionToken"],
            }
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
