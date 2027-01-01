import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import photomaster_print.imaging.preview as preview_module
from photomaster_print.errors import AgentError
from photomaster_print.images import ImageStore
from photomaster_print.imaging.preview import calculate_n_up_layout, compose_print_page
from photomaster_print.models import (
    ColorOwner,
    ColorModeCapability,
    CropRect,
    FitMode,
    OrientationMode,
    PaperSizeOption,
    PrintJob,
    PrintJobStatus,
    PrintOption,
    PrintPhoto,
    PrintSettings,
    PrinterCapabilities,
    RenderingIntent,
    SheetLayout,
)
from photomaster_print.storage import StateStore
from photomaster_print.jobs import JobService


SETTINGS = PrintSettings(
    "Photo Printer",
    "photo-4x6",
    101.6,
    152.4,
    FitMode.FIT,
    "photo-paper",
    "high",
    False,
    "local-profile",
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


class FakePrinterService:
    def __init__(self, capabilities=CAPABILITIES):
        self.capabilities = capabilities
        self.capability_contexts = []

    def get_capabilities(self, printer_name, paper_size_id=None, media_type_id=None):
        if printer_name != SETTINGS.printer_name:
            raise AgentError("PRINTER_NOT_FOUND", "Printer was not found.", 404)
        self.capability_contexts.append((paper_size_id, media_type_id))
        return self.capabilities


class FakePrintAdapter:
    can_cancel = True

    def __init__(self):
        self.resolution = (254, 254)
        self.resolution_entered = threading.Event()
        self.resolution_release = threading.Event()
        self.hold_resolution = False
        self.submit_entered = threading.Event()
        self.submission_release = threading.Event()
        self.exception_release = threading.Event()
        self.abort_acknowledged = threading.Event()
        self.cancel_observed = threading.Event()
        self.cancel_event = None
        self.acknowledge_cancellation = False
        self.raise_on_submit = None
        self.submitted = []

    def get_resolution(self, settings):
        self.resolution_entered.set()
        if self.hold_resolution:
            self.resolution_release.wait(2)
        if self.resolution_release.is_set():
            return self.resolution
        return self.resolution

    def submit(self, page, settings, progress, cancelled):
        self.cancel_event = cancelled
        self.submitted.append((page, settings))
        self.submit_entered.set()
        progress(37)
        if self.acknowledge_cancellation:
            cancelled.wait()
            self.cancel_observed.set()
            self.abort_acknowledged.wait()
            raise AgentError(
                "PRINT_CANCELLED",
                "The printer acknowledged cancellation.",
                409,
            )
        if self.raise_on_submit is not None:
            self.exception_release.wait()
            raise self.raise_on_submit
        self.submission_release.wait()


class JobServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.image_path = root / "photo.png"
        Image.new("RGB", (20, 30), "blue").save(self.image_path)
        self.images = ImageStore()
        self.image_id = self.images.open_image(self.image_path).id
        self.database = root / "state.sqlite3"
        self.store = StateStore(self.database)
        self.adapter = FakePrintAdapter()
        self.adapter.submission_release.set()
        self.printers = FakePrinterService()
        self.service = JobService(
            self.images,
            self.printers,
            self.adapter,
            self.store,
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def wait_for_status(self, job_id, status):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            job = self.service.get(job_id)
            if job.status is status:
                return job
            time.sleep(0.005)
        self.fail(f"job did not reach {status.value}")

    def test_job_validation_requests_capabilities_for_selected_paper_and_media(self):
        self.assertEqual(self.service._validate_settings(SETTINGS), "4 x 6 in")
        self.assertEqual(
            self.printers.capability_contexts,
            [(SETTINGS.paper_size_id, SETTINGS.media_type_id)],
        )

    def test_job_service_rejects_copy_counts_outside_one_through_ninety_nine(self):
        settings = replace(SETTINGS)
        settings.copies = 100

        with self.assertRaises(AgentError) as raised:
            self.service.create(self.image_id, settings)

        self.assertEqual(raised.exception.code, "INVALID_PRINT_SETTINGS")
        self.assertFalse(self.adapter.submit_entered.is_set())

    def wait_for_terminal_cleanup(self, job_id):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if self.service.get(job_id).status in (
                PrintJobStatus.COMPLETED,
                PrintJobStatus.FAILED,
                PrintJobStatus.CANCELLED,
            ):
                return
            time.sleep(0.005)

    def test_valid_job_returns_queued_then_reports_progress_and_completion(self):
        self.adapter.submission_release.clear()

        queued = self.service.create(self.image_id, SETTINGS)
        self.assertEqual(queued.status, PrintJobStatus.QUEUED)
        self.adapter.submit_entered.wait(2)
        printing = self.service.get(queued.id)
        self.assertEqual(printing.status, PrintJobStatus.PRINTING)
        self.assertEqual(printing.progress_percent, 37)

        self.adapter.submission_release.set()
        completed = self.wait_for_status(queued.id, PrintJobStatus.COMPLETED)

        self.assertEqual(completed.progress_percent, 100)
        self.assertFalse(completed.can_cancel)
        logs = StateStore(self.database).list_print_logs()
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0].job_status, PrintJobStatus.COMPLETED)
        self.assertEqual(logs[0].image_file_name, "photo.png")
        self.assertEqual(logs[0].printer_name, SETTINGS.printer_name)

    def test_pause_resume_cancel_use_owned_spooler_job(self):
        spooler = {"status": "printing"}

        def submit_pages(pages, settings, progress, cancelled, job_started):
            job_started(41)
            self.adapter.submit(pages[0], settings, progress, cancelled)

        self.adapter.submit_pages_with_job_id = submit_pages
        self.adapter.get_spooler_job_status = lambda _printer, _job_id: spooler["status"]

        def pause(_printer, _job_id):
            spooler["status"] = "paused"

        def resume(_printer, _job_id):
            spooler["status"] = "printing"

        def cancel(_printer, _job_id):
            spooler["status"] = "cancelled"

        self.adapter.pause_spooler_job = pause
        self.adapter.resume_spooler_job = resume
        self.adapter.cancel_spooler_job = cancel

        with self.assertRaises(AgentError) as raised:
            self.service.pause("not-a-photomaster-job")
        self.assertEqual(raised.exception.code, "JOB_NOT_FOUND")

        queued = self.service.create(self.image_id, SETTINGS)
        self.assertTrue(self.adapter.submit_entered.wait(2))
        persisted = StateStore(self.database).get_queue_job(queued.id)
        self.assertIsNotNone(persisted)
        self.assertEqual(persisted.spooler_job_id, 41)
        self.assertEqual(self.service.get(queued.id).spooler_job_id, 41)
        self.assertEqual(self.service._spooler_status(persisted), "printing")

        paused = self.service.pause(queued.id)
        self.assertEqual(paused.status, PrintJobStatus.PAUSED)
        resumed = self.service.resume(queued.id)
        self.assertEqual(resumed.status, PrintJobStatus.PRINTING)
        cancelled = self.service.cancel(queued.id)
        self.assertEqual(cancelled.status, PrintJobStatus.CANCELLED)
        self.assertEqual(self.store.get_queue_job(queued.id).status, PrintJobStatus.CANCELLED)

    def test_paused_local_job_blocks_another_job_and_can_be_cancelled(self):
        self.adapter.hold_resolution = True
        queued = self.service.create(self.image_id, SETTINGS)
        self.assertTrue(self.adapter.resolution_entered.wait(2))

        paused = self.service.pause(queued.id)
        self.assertEqual(paused.status, PrintJobStatus.PAUSED)
        with self.assertRaises(AgentError) as raised:
            self.service.create(self.image_id, SETTINGS)
        self.assertEqual(raised.exception.code, "JOB_ALREADY_ACTIVE")

        self.service.cancel(queued.id)
        self.adapter.resolution_release.set()
        cancelled = self.wait_for_status(queued.id, PrintJobStatus.CANCELLED)
        self.assertEqual(cancelled.status, PrintJobStatus.CANCELLED)

    def test_missing_spooler_job_is_reported_as_unknown(self):
        from datetime import datetime

        job = PrintJob(
            "persisted-job",
            PrintJobStatus.PRINTING,
            20,
            True,
            printer_name=SETTINGS.printer_name,
            image_summary="photo.png",
            created_at=datetime.now().astimezone().isoformat(),
            spooler_job_id=73,
        )
        self.store.save_queue_job(job)
        self.store.save_queue_job(
            PrintJob(
                "completed-job",
                PrintJobStatus.COMPLETED,
                100,
                False,
                printer_name=SETTINGS.printer_name,
                image_summary="older-photo.png",
                created_at=datetime.now().astimezone().isoformat(),
            )
        )
        self.adapter.get_spooler_job_status = lambda _printer, _job_id: None

        listed = self.service.list_queue()

        self.assertEqual(listed[0].status, PrintJobStatus.UNKNOWN)
        self.assertEqual([entry.id for entry in listed], [job.id])
        self.assertFalse(listed[0].can_cancel)
        self.assertIsNotNone(listed[0].status_message)
        self.assertEqual(self.store.get_queue_job(job.id).status, PrintJobStatus.UNKNOWN)
        with self.assertRaises(AgentError):
            self.service.pause(job.id)
        with self.assertRaises(AgentError):
            self.service.cancel(job.id)

    def test_get_reconciles_spooler_status_for_an_unknown_job(self):
        from datetime import datetime

        job = PrintJob(
            "reconciled-job",
            PrintJobStatus.UNKNOWN,
            100,
            False,
            printer_name=SETTINGS.printer_name,
            image_summary="photo.png",
            created_at=datetime.now().astimezone().isoformat(),
            submitted_at=datetime.now().astimezone().isoformat(),
            spooler_job_id=75,
        )
        self.store.save_queue_job(job)
        self.adapter.get_spooler_job_status = lambda _printer, _job_id: "completed"

        refreshed = self.service.get(job.id)

        self.assertEqual(refreshed.status, PrintJobStatus.COMPLETED)
        self.assertEqual(self.store.get_queue_job(job.id).status, PrintJobStatus.COMPLETED)

    def test_submitted_job_without_spooler_id_is_never_marked_completed(self):
        def submit_pages(pages, settings, progress, cancelled, job_started):
            job_started(None)
            self.adapter.submit(pages[0], settings, progress, cancelled)

        self.adapter.submit_pages_with_job_id = submit_pages
        queued = self.service.create(self.image_id, SETTINGS)
        unconfirmed = self.wait_for_status(queued.id, PrintJobStatus.UNKNOWN)

        self.assertIsNotNone(unconfirmed.submitted_at)
        self.assertIsNone(unconfirmed.spooler_job_id)
        self.assertIn("not confirmed", unconfirmed.status_message)

    def test_rejected_spooler_control_is_not_reported_as_success(self):
        from datetime import datetime

        job = PrintJob(
            "rejected-job",
            PrintJobStatus.PRINTING,
            20,
            True,
            printer_name=SETTINGS.printer_name,
            image_summary="photo.png",
            created_at=datetime.now().astimezone().isoformat(),
            spooler_job_id=74,
        )
        self.store.save_queue_job(job)
        self.adapter.get_spooler_job_status = lambda _printer, _job_id: "printing"
        self.adapter.pause_spooler_job = lambda _printer, _job_id: None

        with self.assertRaises(AgentError) as raised:
            self.service.pause(job.id)

        self.assertEqual(raised.exception.code, "PRINT_JOB_STATE_UNKNOWN")
        self.assertEqual(self.store.get_queue_job(job.id).status, PrintJobStatus.UNKNOWN)

    def test_n_up_job_submits_all_ordered_crops_as_one_paginated_job(self):
        image_ids = []
        for index, color in enumerate(("red", "green", "blue")):
            path = self.image_path.parent / f"ordered-{index}.png"
            Image.new("RGB", (20, 30), color).save(path)
            image_ids.append(self.images.open_image(path).id)
        photos = [PrintPhoto(image_id, CropRect(0, 0, 20, 30)) for image_id in image_ids]
        self.adapter.submitted_pages = []

        def submit_pages(pages, settings, progress, cancelled):
            self.adapter.submitted_pages.extend(pages)
            progress(95)

        self.adapter.submit_pages = submit_pages
        queued = self.service.create(
            image_ids[0],
            SETTINGS,
            photos=photos,
            sheet=SheetLayout("35x45", 1),
        )
        completed = self.wait_for_status(queued.id, PrintJobStatus.COMPLETED)

        self.assertEqual(completed.status, PrintJobStatus.COMPLETED)
        self.assertEqual(len(self.adapter.submitted_pages), 3)
        layout = calculate_n_up_layout(
            paper_width_mm=SETTINGS.width_mm,
            paper_height_mm=SETTINGS.height_mm,
            paper_size_id=SETTINGS.paper_size_id,
            photo_width_mm=35,
            photo_height_mm=45,
            photo_count=3,
            photos_per_sheet=1,
            orientation="portrait",
        )
        first = layout["placements"][0]
        sample = (
            round(first["x_mm"] / 25.4 * self.adapter.resolution[0]) + 2,
            round(first["y_mm"] / 25.4 * self.adapter.resolution[1]) + 2,
        )
        self.assertEqual(
            [page.getpixel(sample) for page in self.adapter.submitted_pages],
            [(255, 0, 0), (0, 128, 0), (0, 0, 255)],
        )

    def test_n_up_job_honors_explicit_paper_orientation(self):
        self.adapter.submission_release.set()
        queued = self.service.create(
            self.image_id,
            SETTINGS,
            photos=[PrintPhoto(self.image_id)],
            sheet=SheetLayout("35x45", 1),
        )

        completed = self.wait_for_status(queued.id, PrintJobStatus.COMPLETED)

        self.assertEqual(completed.status, PrintJobStatus.COMPLETED)
        self.assertEqual(self.adapter.submitted[0][1].width_mm, SETTINGS.width_mm)
        self.assertEqual(self.adapter.submitted[0][1].height_mm, SETTINGS.height_mm)

    def test_n_up_job_downsizes_sources_before_retaining_the_batch(self):
        large_path = Path(self.temp_dir.name) / "large-n-up.png"
        Image.new("RGB", (4000, 3000), "blue").save(large_path)
        large_image_id = self.images.open_image(large_path).id
        original_compose = preview_module.compose_n_up_pages
        captured_sizes = []

        def capture_sources(sources, *args, **kwargs):
            captured_sizes.extend(source.size for source in sources)
            return original_compose(sources, *args, **kwargs)

        with patch(
            "photomaster_print.jobs.preview.compose_n_up_pages",
            side_effect=capture_sources,
        ):
            queued = self.service.create(
                large_image_id,
                SETTINGS,
                photos=[PrintPhoto(large_image_id)],
                sheet=SheetLayout("35x45", 1),
            )
            completed = self.wait_for_status(queued.id, PrintJobStatus.COMPLETED)

        self.assertEqual(completed.status, PrintJobStatus.COMPLETED)
        self.assertTrue(captured_sizes)
        self.assertLessEqual(captured_sizes[0][0], round(35 / 25.4 * self.adapter.resolution[0]))
        self.assertLessEqual(captured_sizes[0][1], round(45 / 25.4 * self.adapter.resolution[1]))

    def test_auto_orientation_is_resolved_before_driver_submission(self):
        landscape_path = Path(self.temp_dir.name) / "landscape.png"
        Image.new("RGB", (30, 20), "blue").save(landscape_path)
        landscape_id = self.images.open_image(landscape_path).id
        automatic = replace(SETTINGS, orientation_mode=OrientationMode.AUTO)

        queued = self.service.create(landscape_id, automatic)
        completed = self.wait_for_status(queued.id, PrintJobStatus.COMPLETED)

        self.assertEqual(completed.status, PrintJobStatus.COMPLETED)
        submitted_page, submitted_settings = self.adapter.submitted[0]
        self.assertEqual((submitted_settings.width_mm, submitted_settings.height_mm), (152.4, 101.6))
        self.assertIs(submitted_settings.orientation_mode, OrientationMode.LANDSCAPE)
        self.assertEqual(submitted_page.size, (1524, 1016))

    def test_single_photo_job_applies_the_selected_crop_aspect_ratio(self):
        with patch(
            "photomaster_print.imaging.preview.compose_print_page",
            wraps=compose_print_page,
        ) as composer:
            queued = self.service.create(
                self.image_id,
                SETTINGS,
                crop_aspect_ratio=1,
            )
            completed = self.wait_for_status(queued.id, PrintJobStatus.COMPLETED)

        self.assertEqual(completed.status, PrintJobStatus.COMPLETED)
        effective_crop = composer.call_args.args[3]
        self.assertAlmostEqual(effective_crop.width / effective_crop.height, 1)
        self.assertGreaterEqual(effective_crop.x, 0)
        self.assertGreaterEqual(effective_crop.y, 0)
        self.assertLessEqual(effective_crop.x + effective_crop.width, 20)
        self.assertLessEqual(effective_crop.y + effective_crop.height, 30)

    def test_n_up_job_rejects_batches_over_render_pixel_budget(self):
        self.adapter.submit_pages = lambda *args: self.fail("oversized batch reached the adapter")
        queued = self.service.create(
            self.image_id,
            SETTINGS,
            photos=[PrintPhoto(self.image_id) for _ in range(100)],
            sheet=SheetLayout("35x45", 1),
        )

        failed = self.wait_for_status(queued.id, PrintJobStatus.FAILED)

        self.assertEqual(failed.status, PrintJobStatus.FAILED)
        self.assertIn("supported render size", failed.error_message)
        self.assertEqual(self.adapter.submitted, [])

    def test_invalid_settings_never_reach_the_print_adapter(self):
        invalid = replace(SETTINGS, paper_size_id="unknown")

        with self.assertRaises(AgentError) as raised:
            self.service.create(self.image_id, invalid)

        self.assertEqual(raised.exception.code, "UNSUPPORTED_PRINT_SETTINGS")
        self.assertEqual(self.adapter.submitted, [])
        self.assertFalse(self.adapter.resolution_entered.is_set())

    def test_unsupported_high_speed_is_rejected_before_job_is_queued(self):
        unsupported = replace(SETTINGS)
        unsupported.high_speed = True

        with self.assertRaises(AgentError) as raised:
            self.service.create(self.image_id, unsupported)

        self.assertEqual(raised.exception.code, "UNSUPPORTED_PRINT_SETTINGS")
        self.assertIsNone(self.service._active_job_id)
        self.assertFalse(self.adapter.resolution_entered.is_set())

    def test_unsupported_color_mode_is_rejected_before_job_is_queued(self):
        unsupported = replace(SETTINGS, color_mode_id="driver-monochrome")

        with self.assertRaises(AgentError) as raised:
            self.service.create(self.image_id, unsupported)

        self.assertEqual(raised.exception.code, "UNSUPPORTED_PRINT_SETTINGS")
        self.assertIsNone(self.service._active_job_id)
        self.assertFalse(self.adapter.resolution_entered.is_set())

    def test_job_accepts_only_the_driver_reported_color_mode(self):
        self.printers.capabilities = replace(
            CAPABILITIES,
            color_mode=ColorModeCapability(
                [
                    PrintOption("driver-color", "Color", "Color"),
                    PrintOption("driver-monochrome", "Monochrome", "Black and white"),
                ],
                "driver-color",
            ),
        )
        selected = replace(SETTINGS, color_mode_id="driver-monochrome")

        self.assertEqual(self.service._validate_settings(selected), "4 x 6 in")
        with self.assertRaises(AgentError) as raised:
            self.service._validate_settings(replace(selected, color_mode_id="unsupported"))

        self.assertEqual(raised.exception.code, "UNSUPPORTED_PRINT_SETTINGS")

    def test_driver_borderless_claim_is_rejected_before_job_is_queued(self):
        self.printers.capabilities = replace(CAPABILITIES, supports_borderless=True)

        try:
            with self.assertRaises(AgentError) as raised:
                self.service.create(self.image_id, replace(SETTINGS, borderless=True))
        finally:
            self.service.shutdown()

        self.assertEqual(raised.exception.code, "UNSUPPORTED_PRINT_SETTINGS")
        self.assertFalse(self.adapter.resolution_entered.is_set())
        self.assertFalse(self.adapter.submitted)

    def test_landscape_job_accepts_swapped_supported_paper_dimensions(self):
        landscape = replace(SETTINGS, width_mm=152.4, height_mm=101.6)

        queued = self.service.create(self.image_id, landscape)
        self.assertTrue(self.adapter.submit_entered.wait(2))
        completed = self.wait_for_status(queued.id, PrintJobStatus.COMPLETED)

        self.assertEqual(completed.status, PrintJobStatus.COMPLETED)
        self.assertEqual(self.adapter.submitted[0][0].size, (1524, 1016))

    def test_invalid_fit_mode_never_reaches_the_print_adapter(self):
        invalid = replace(SETTINGS, fit_mode="sideways")

        try:
            queued = self.service.create(self.image_id, invalid)
        except AgentError as error:
            self.assertEqual(error.code, "INVALID_PRINT_SETTINGS")
        else:
            self.wait_for_status(queued.id, PrintJobStatus.FAILED)
            self.fail("invalid fit mode was accepted for a print job")
        self.assertFalse(self.adapter.resolution_entered.is_set())
        self.assertEqual(self.adapter.submitted, [])

    def test_driver_exception_becomes_failed_with_user_readable_error_and_log(self):
        self.adapter.raise_on_submit = RuntimeError("private driver detail")
        self.adapter.exception_release.set()

        queued = self.service.create(self.image_id, SETTINGS)
        failed = self.wait_for_status(queued.id, PrintJobStatus.FAILED)

        self.assertTrue(failed.error_message)
        self.assertNotIn("private driver detail", failed.error_message)
        self.assertEqual(StateStore(self.database).list_print_logs()[0].job_status, PrintJobStatus.FAILED)

    def test_cancel_before_submission_stops_job_and_persists_cancelled_log(self):
        self.adapter.resolution_entered.clear()
        self.adapter.resolution_release.clear()
        self.adapter.get_resolution = self.block_resolution

        queued = self.service.create(self.image_id, SETTINGS)
        self.assertTrue(self.adapter.resolution_entered.wait(2))
        self.service.cancel(queued.id)
        self.adapter.resolution_release.set()
        cancelled = self.wait_for_status(queued.id, PrintJobStatus.CANCELLED)

        self.assertFalse(self.adapter.submitted)
        self.assertFalse(cancelled.can_cancel)
        self.assertEqual(StateStore(self.database).list_print_logs()[0].job_status, PrintJobStatus.CANCELLED)

    def test_job_remains_cancellable_before_submission_without_driver_abort_support(self):
        self.adapter.can_cancel = False
        self.adapter.resolution_entered.clear()
        self.adapter.resolution_release.clear()
        self.adapter.get_resolution = self.block_resolution

        queued = self.service.create(self.image_id, SETTINGS)
        self.assertTrue(self.adapter.resolution_entered.wait(2))
        cancel_response = self.service.cancel(queued.id)
        self.adapter.resolution_release.set()

        terminal = self.wait_for_status(queued.id, PrintJobStatus.CANCELLED)

        self.assertTrue(queued.can_cancel)
        self.assertTrue(cancel_response.can_cancel)
        self.assertEqual(terminal.status, PrintJobStatus.CANCELLED)

    def test_uninterruptible_submission_reports_can_cancel_false(self):
        self.adapter.can_cancel = False
        self.adapter.submission_release.clear()

        queued = self.service.create(self.image_id, SETTINGS)
        self.assertTrue(self.adapter.submit_entered.wait(2))

        printing = self.service.get(queued.id)
        cancel_response = self.service.cancel(queued.id)
        self.adapter.submission_release.set()
        completed = self.wait_for_status(queued.id, PrintJobStatus.COMPLETED)

        self.assertFalse(printing.can_cancel)
        self.assertFalse(cancel_response.can_cancel)
        self.assertEqual(completed.status, PrintJobStatus.COMPLETED)

    def block_resolution(self, settings):
        self.adapter.resolution_entered.set()
        self.adapter.resolution_release.wait(2)
        return self.adapter.resolution

    def test_cancel_during_submission_wins_over_adapter_exception_race(self):
        self.adapter.acknowledge_cancellation = True

        queued = self.service.create(self.image_id, SETTINGS)
        self.assertTrue(self.adapter.submit_entered.wait(2))
        self.service.cancel(queued.id)
        self.adapter.abort_acknowledged.set()
        cancelled = self.wait_for_status(queued.id, PrintJobStatus.CANCELLED)

        self.assertEqual(cancelled.status, PrintJobStatus.CANCELLED)
        self.assertEqual(StateStore(self.database).list_print_logs()[0].job_status, PrintJobStatus.CANCELLED)

    def test_cancel_after_successful_submission_cannot_rewrite_completed_state(self):
        self.adapter.submission_release.clear()

        queued = self.service.create(self.image_id, SETTINGS)
        self.assertTrue(self.adapter.submit_entered.wait(2))
        self.service.cancel(queued.id)
        self.adapter.submission_release.set()
        completed = self.wait_for_status(queued.id, PrintJobStatus.COMPLETED)

        self.assertEqual(completed.status, PrintJobStatus.COMPLETED)
        self.assertEqual(StateStore(self.database).list_print_logs()[0].job_status, PrintJobStatus.COMPLETED)

    def test_driver_exception_after_cancel_request_is_not_treated_as_acknowledged_abort(self):
        self.adapter.raise_on_submit = RuntimeError("driver failed before abort")
        self.adapter.exception_release.clear()

        queued = self.service.create(self.image_id, SETTINGS)
        self.assertTrue(self.adapter.submit_entered.wait(2))
        self.service.cancel(queued.id)
        self.adapter.exception_release.set()
        failed = self.wait_for_status(queued.id, PrintJobStatus.FAILED)

        self.assertTrue(failed.error_message)
        self.assertEqual(StateStore(self.database).list_print_logs()[0].job_status, PrintJobStatus.FAILED)

    def test_batch_submission_is_ordered_and_serial(self):
        self.adapter.submission_release.clear()
        first = self.service.create(self.image_id, SETTINGS)
        self.assertTrue(self.adapter.submit_entered.wait(2))

        with self.assertRaises(AgentError) as raised:
            self.service.create(self.image_id, SETTINGS)

        self.assertEqual(raised.exception.code, "JOB_ALREADY_ACTIVE")
        self.assertEqual(len(self.adapter.submitted), 1)
        self.adapter.submission_release.set()
        self.wait_for_status(first.id, PrintJobStatus.COMPLETED)

        self.adapter.submission_release.clear()
        self.adapter.submit_entered.clear()
        second = self.service.create(self.image_id, SETTINGS)
        self.assertTrue(self.adapter.submit_entered.wait(2))
        self.assertEqual(len(self.adapter.submitted), 2)
        self.adapter.submission_release.set()
        self.assertEqual(self.wait_for_status(second.id, PrintJobStatus.COMPLETED).status, PrintJobStatus.COMPLETED)
        self.assertEqual(raised.exception.status, 409)
        self.adapter.submission_release.set()
        self.wait_for_status(first.id, PrintJobStatus.COMPLETED)

    def test_terminal_state_is_not_visible_until_terminal_log_is_persisted(self):
        self.adapter.submission_release.clear()
        log_started = threading.Event()
        log_release = threading.Event()
        add_log = self.store.add_print_log

        def block_terminal_log(entry):
            log_started.set()
            log_release.wait(2)
            add_log(entry)

        self.store.add_print_log = block_terminal_log
        queued = self.service.create(self.image_id, SETTINGS)
        self.assertTrue(self.adapter.submit_entered.wait(2))
        self.adapter.submission_release.set()
        self.assertTrue(log_started.wait(2))

        self.assertEqual(self.service.get(queued.id).status, PrintJobStatus.PRINTING)
        log_release.set()
        self.assertEqual(self.wait_for_status(queued.id, PrintJobStatus.COMPLETED).status, PrintJobStatus.COMPLETED)

    def test_shutdown_cancels_active_job_waits_for_log_and_rejects_new_jobs(self):
        self.adapter.acknowledge_cancellation = True
        log_started = threading.Event()
        log_release = threading.Event()
        add_log = self.store.add_print_log

        def block_terminal_log(entry):
            log_started.set()
            log_release.wait()
            add_log(entry)

        self.store.add_print_log = block_terminal_log
        queued = self.service.create(self.image_id, SETTINGS)
        self.assertTrue(self.adapter.submit_entered.wait(2))
        shutdown_done = threading.Event()
        shutdown_errors = []

        def run_shutdown():
            try:
                self.service.shutdown()
            except Exception as error:
                shutdown_errors.append(error)
            finally:
                shutdown_done.set()

        shutdown_thread = threading.Thread(target=run_shutdown)
        shutdown_thread.start()
        try:
            self.assertTrue(self.adapter.cancel_observed.wait(2))
            self.adapter.abort_acknowledged.set()
            self.assertTrue(log_started.wait(2))
            self.assertFalse(shutdown_done.is_set())
            log_release.set()
            self.assertTrue(shutdown_done.wait(2))
            self.assertFalse(shutdown_errors)
            self.assertEqual(self.service.get(queued.id).status, PrintJobStatus.CANCELLED)
            self.assertEqual(StateStore(self.database).list_print_logs()[0].job_status, PrintJobStatus.CANCELLED)
            with self.assertRaises(AgentError) as raised:
                self.service.create(self.image_id, SETTINGS)
            self.assertEqual(raised.exception.code, "JOB_SERVICE_SHUTTING_DOWN")
        finally:
            self.adapter.abort_acknowledged.set()
            if self.adapter.cancel_event is not None:
                self.adapter.cancel_event.set()
            log_release.set()
            shutdown_thread.join(2)
            self.wait_for_terminal_cleanup(queued.id)

    def test_shutdown_surfaces_terminal_log_persistence_failure(self):
        def fail_terminal_log(entry):
            raise OSError("disk full")

        self.store.add_print_log = fail_terminal_log

        queued = self.service.create(self.image_id, SETTINGS)
        completed = self.wait_for_status(queued.id, PrintJobStatus.COMPLETED)

        self.assertIn("history could not be saved", completed.error_message)
        self.assertEqual(completed.status, PrintJobStatus.COMPLETED)
        with self.assertRaises(AgentError) as raised:
            self.service.shutdown()

        self.assertEqual(raised.exception.code, "JOB_LOG_PERSISTENCE_FAILED")
        self.assertEqual(raised.exception.status, 503)
        self.assertEqual(self.service.get(queued.id).status, PrintJobStatus.COMPLETED)
        self.assertIn("history could not be saved", self.service.get(queued.id).error_message)


if __name__ == "__main__":
    unittest.main()
