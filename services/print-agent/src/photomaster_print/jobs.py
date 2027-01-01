"""Bounded asynchronous print-job orchestration."""

import math
import threading
import uuid
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps

from .errors import AgentError
from .images import ImageStore
from .imaging import preview
from .models import (
    ColorOwner,
    CropRect,
    FitMode,
    PrintJob,
    PrintJobStatus,
    PrintLogEntry,
    PageMargins,
    PrintPhoto,
    PrintSettings,
    RenderingIntent,
    SheetLayout,
    is_valid_copy_count,
)
from .printers.base import (
    PrinterService,
    borderless_selection_supported,
    color_mode_selection_supported,
    high_speed_selection_supported,
)
from .printers.gdi import PrintAdapter
from .storage import StateStore


class JobService:
    """Runs no more than one queued, paused, or printing job per agent process."""

    def __init__(
        self,
        image_store: ImageStore,
        printer_service: PrinterService,
        adapter: PrintAdapter,
        store: StateStore,
    ) -> None:
        self._image_store = image_store
        self._printer_service = printer_service
        self._adapter = adapter
        self._store = store
        self._lock = threading.RLock()
        self._jobs: dict[str, PrintJob] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._resume_events: dict[str, threading.Event] = {}
        self._submission_started: set[str] = set()
        self._controlled_job_ids: set[str] = set()
        self._job_details: dict[str, tuple[str, PrintSettings, str, CropRect | None]] = {}
        self._log_persistence_failures: dict[str, str] = {}
        self._active_job_id: str | None = None
        self._worker: threading.Thread | None = None
        self._shutting_down = False

    def create(
        self,
        image_id: str,
        settings: PrintSettings,
        crop: CropRect | None = None,
        photos: list[PrintPhoto] | None = None,
        sheet: SheetLayout | None = None,
        crop_aspect_ratio: float | None = None,
    ) -> PrintJob:
        with self._lock:
            if self._shutting_down:
                raise AgentError(
                    "JOB_SERVICE_SHUTTING_DOWN",
                    "The print service is shutting down and cannot accept new jobs.",
                    503,
                )
            if self._active_job_id is not None:
                active = self._jobs[self._active_job_id]
                if active.status in (
                    PrintJobStatus.QUEUED,
                    PrintJobStatus.PAUSED,
                    PrintJobStatus.PRINTING,
                ):
                    raise AgentError(
                        "JOB_ALREADY_ACTIVE",
                        "A print job is already queued or printing.",
                        409,
                    )

        selected_photos = list(photos) if photos else [
            PrintPhoto(image_id, crop, crop_aspect_ratio)
        ]
        if sheet is not None and not photos:
            raise AgentError("INVALID_SHEET_LAYOUT", "Select photos for the sheet.", 400)
        image_paths = []
        file_names = []
        for index, photo in enumerate(selected_photos):
            metadata = self._image_store.get_metadata(photo.image_id)
            image_path = self._image_store.get_local_path(photo.image_id)
            with Image.open(image_path) as source:
                image_size = ImageOps.exif_transpose(source).size
            effective_crop = (
                preview.fit_crop_to_aspect_ratio(
                    photo.crop,
                    image_size,
                    photo.crop_aspect_ratio,
                )
                if photo.crop_aspect_ratio is not None
                else photo.crop
            )
            if effective_crop is not None:
                preview.validate_crop(effective_crop, image_size)
            selected_photos[index] = PrintPhoto(
                photo.image_id,
                effective_crop,
                photo.crop_aspect_ratio,
            )
            image_paths.append(image_path)
            file_names.append(metadata.file_name)

        if sheet is None:
            crop = selected_photos[0].crop
        if sheet is not None:
            settings, layout = preview.resolve_sheet_settings(settings, sheet, len(selected_photos))
            if layout["pages"] > 1 and not callable(getattr(self._adapter, "submit_pages", None)):
                raise AgentError(
                    "MULTIPAGE_PRINT_UNAVAILABLE",
                    "The selected print adapter cannot submit a multi-page sheet job.",
                    503,
                )
        else:
            with Image.open(image_paths[0]) as source:
                settings = preview.resolve_orientation_settings(
                    ImageOps.exif_transpose(source).size,
                    settings,
                    selected_photos[0].crop,
                )
        paper_name = self._validate_settings(settings)
        job_id = uuid.uuid4().hex
        job = PrintJob(
            job_id,
            PrintJobStatus.QUEUED,
            0,
            True,
            printer_name=settings.printer_name,
            image_summary=", ".join(file_names),
            created_at=datetime.now().astimezone().isoformat(),
            can_pause=True,
        )
        cancelled = threading.Event()
        resumed = threading.Event()
        resumed.set()
        ready = threading.Event()

        with self._lock:
            if self._shutting_down:
                raise AgentError(
                    "JOB_SERVICE_SHUTTING_DOWN",
                    "The print service is shutting down and cannot accept new jobs.",
                    503,
                )
            if self._active_job_id is not None:
                active = self._jobs[self._active_job_id]
                if active.status in (
                    PrintJobStatus.QUEUED,
                    PrintJobStatus.PAUSED,
                    PrintJobStatus.PRINTING,
                ):
                    raise AgentError(
                        "JOB_ALREADY_ACTIVE",
                        "A print job is already queued or printing.",
                        409,
                    )
            self._store.save_queue_job(job)
            self._jobs[job_id] = job
            self._cancel_events[job_id] = cancelled
            self._resume_events[job_id] = resumed
            self._job_details[job_id] = (", ".join(file_names), settings, paper_name, crop)
            self._active_job_id = job_id
            worker = threading.Thread(
                target=self._run_job,
                args=(job_id, image_paths, settings, cancelled, ready, selected_photos, sheet),
                name="photomaster-print-job",
                daemon=False,
            )
            self._worker = worker
            worker.start()
            queued_snapshot = replace(job)
            ready.set()
            return queued_snapshot

    def shutdown(self) -> None:
        with self._lock:
            self._shutting_down = True
            worker = self._worker
            job_id = self._active_job_id
            if job_id is not None and (
                self._jobs[job_id].can_cancel
                or self._jobs[job_id].status is PrintJobStatus.PAUSED
            ):
                self._cancel_events[job_id].set()
                self._resume_events[job_id].set()
        if worker is not None and worker is not threading.current_thread():
            worker.join()
        self._close_adapter()
        with self._lock:
            if self._log_persistence_failures:
                raise AgentError(
                    "JOB_LOG_PERSISTENCE_FAILED",
                    "A terminal print-job status or log could not be saved to local history.",
                    503,
                )

    def get(self, job_id: str) -> PrintJob:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            job = self._store.get_queue_job(job_id)
        if job is None:
            raise AgentError("JOB_NOT_FOUND", "Print job was not found.", 404)
        job = replace(job)
        if job.spooler_job_id is not None and job.status not in (
            PrintJobStatus.COMPLETED,
            PrintJobStatus.FAILED,
            PrintJobStatus.CANCELLED,
        ):
            status = self._spooler_status(job)
            if status is None:
                job.status = PrintJobStatus.UNKNOWN
                job.status_message = "The Windows Print Spooler did not confirm this job's current state."
                job.can_cancel = False
                job.can_pause = False
                job.can_resume = False
            else:
                self._apply_spooler_status(job, status)
            self._persist_queue_job(job)
            with self._lock:
                current = self._jobs.get(job_id)
                if current is not None:
                    current.status = job.status
                    current.status_message = job.status_message
                    current.can_cancel = job.can_cancel
                    current.can_pause = job.can_pause
                    current.can_resume = job.can_resume
        return replace(job)

    def cancel(self, job_id: str) -> PrintJob:
        spooler_job = None
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                job = self._store.get_queue_job(job_id)
            if job is None:
                raise AgentError("JOB_NOT_FOUND", "Print job was not found.", 404)
            if job.status in (
                PrintJobStatus.QUEUED,
                PrintJobStatus.PRINTING,
                PrintJobStatus.PAUSED,
                PrintJobStatus.UNKNOWN,
            ):
                if job.spooler_job_id is not None:
                    spooler_job = replace(job)
                elif job.status is PrintJobStatus.UNKNOWN or job_id not in self._cancel_events:
                    raise AgentError(
                        "PRINT_JOB_STATE_UNKNOWN",
                        "The print queue job cannot be located, so cancellation was not confirmed.",
                        409,
                    )
                else:
                    self._cancel_events[job_id].set()
                    self._resume_events[job_id].set()
            else:
                return replace(job)
        if spooler_job is not None:
            return self._control_spooler_job(
                spooler_job,
                "cancel",
                PrintJobStatus.CANCELLED,
            )
        with self._lock:
            return replace(job)

    def list_queue(self) -> list[PrintJob]:
        with self._lock:
            jobs = {job.id: replace(job) for job in self._jobs.values()}
        for job in self._store.list_queue_jobs():
            jobs.setdefault(job.id, job)
        queue = list(jobs.values())
        for job in queue:
            if job.spooler_job_id is not None and job.status not in (
                PrintJobStatus.COMPLETED,
                PrintJobStatus.FAILED,
                PrintJobStatus.CANCELLED,
            ):
                status = self._spooler_status(job)
                if status is None:
                    job.status = PrintJobStatus.UNKNOWN
                    job.status_message = "The Windows Print Spooler did not confirm this job's current state."
                    job.can_cancel = False
                    job.can_pause = False
                    job.can_resume = False
                else:
                    self._apply_spooler_status(job, status)
                self._persist_queue_job(job)
            elif (
                job.spooler_job_id is None
                and (
                    job.submitted_at is not None
                    or job.id not in self._resume_events
                )
                and job.status in (
                    PrintJobStatus.QUEUED,
                    PrintJobStatus.PRINTING,
                    PrintJobStatus.PAUSED,
                )
            ):
                job.status = PrintJobStatus.UNKNOWN
                job.status_message = (
                    "The Windows Print Spooler did not provide a job identifier."
                    if job.submitted_at is not None
                    else "The agent cannot confirm this job because no Windows print-queue identifier was saved."
                )
                job.can_cancel = False
                job.can_pause = False
                job.can_resume = False
                self._persist_queue_job(job)
        active_statuses = {
            PrintJobStatus.QUEUED,
            PrintJobStatus.PRINTING,
            PrintJobStatus.PAUSED,
            PrintJobStatus.UNKNOWN,
        }
        return sorted(
            (job for job in queue if job.status in active_statuses),
            key=lambda job: job.submitted_at or job.created_at or "",
            reverse=True,
        )

    def pause(self, job_id: str) -> PrintJob:
        return self._change_job_state(job_id, "pause", PrintJobStatus.PAUSED)

    def resume(self, job_id: str) -> PrintJob:
        return self._change_job_state(job_id, "resume", PrintJobStatus.QUEUED)

    def _change_job_state(self, job_id: str, action: str, target: PrintJobStatus) -> PrintJob:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                job = self._store.get_queue_job(job_id)
            if job is None:
                raise AgentError("JOB_NOT_FOUND", "Print job was not found.", 404)
            if job.spooler_job_id is None and job_id in self._resume_events:
                if action == "pause" and job.status in (
                    PrintJobStatus.QUEUED,
                    PrintJobStatus.PRINTING,
                ):
                    if job_id in self._submission_started:
                        raise AgentError(
                            "PRINT_JOB_STATE_UNKNOWN",
                            "The print queue job has started, but its queue identifier is not available yet.",
                            409,
                        )
                    self._resume_events[job_id].clear()
                    job.status = PrintJobStatus.PAUSED
                    job.can_pause = False
                    job.can_resume = True
                    job.status_message = None
                    self._persist_queue_job(job)
                    return replace(job)
                if action == "resume" and job.status is PrintJobStatus.PAUSED:
                    self._resume_events[job_id].set()
                    job.status = PrintJobStatus.QUEUED
                    job.can_pause = True
                    job.can_resume = False
                    job.status_message = None
                    self._persist_queue_job(job)
                    return replace(job)
                raise AgentError(
                    "INVALID_PRINT_JOB_STATE",
                    f"This print job cannot be {action}d from its current state.",
                    409,
                )
        return self._control_spooler_job(job, action, target)

    def _control_spooler_job(
        self,
        job: PrintJob,
        action: str,
        target: PrintJobStatus,
    ) -> PrintJob:
        if job.spooler_job_id is None or job.printer_name is None:
            raise AgentError(
                "PRINT_JOB_STATE_UNKNOWN",
                "The Windows Print Spooler did not confirm this job's identity.",
                409,
            )
        current = self._spooler_status(job)
        allowed = {
            "pause": ("queued", "printing"),
            "resume": ("paused",),
            "cancel": ("queued", "printing", "paused"),
        }[action]
        if current not in allowed:
            job.status = PrintJobStatus.UNKNOWN if current is None else self._status_from_spooler(current)
            job.status_message = (
                "The Windows Print Spooler did not confirm this job's current state."
                if current is None
                else None
            )
            job.can_cancel = False
            job.can_pause = False
            job.can_resume = False
            self._persist_queue_job(job)
            raise AgentError(
                "INVALID_PRINT_JOB_STATE",
                "The print queue did not confirm a state that allows this action.",
                409,
            )
        control = getattr(self._adapter, f"{action}_spooler_job", None)
        if not callable(control):
            raise AgentError(
                "PRINT_QUEUE_CONTROL_UNAVAILABLE",
                "This print adapter cannot control jobs in the Windows Print Spooler.",
                503,
            )
        try:
            control(job.printer_name, job.spooler_job_id)
            confirmed = self._spooler_status(job)
        except AgentError:
            job.status = PrintJobStatus.UNKNOWN
            job.status_message = "The Windows Print Spooler did not confirm the requested action."
            job.can_cancel = False
            job.can_pause = False
            job.can_resume = False
            self._persist_queue_job(job)
            raise
        confirmed_states = (
            {"queued", "printing"}
            if action == "resume"
            else {target.value}
        )
        if confirmed not in confirmed_states:
            job.status = PrintJobStatus.UNKNOWN
            job.status_message = "The Windows Print Spooler did not confirm the requested action."
            job.can_cancel = False
            job.can_pause = False
            job.can_resume = False
            self._persist_queue_job(job)
            raise AgentError(
                "PRINT_JOB_STATE_UNKNOWN",
                "The print queue did not confirm the requested action.",
                409,
            )
        self._apply_spooler_status(job, confirmed)
        with self._lock:
            self._controlled_job_ids.add(job.id)
        self._persist_queue_job(job)
        return replace(job)

    def _spooler_status(self, job: PrintJob) -> str | None:
        getter = getattr(self._adapter, "get_spooler_job_status", None)
        if not callable(getter) or job.spooler_job_id is None or job.printer_name is None:
            return None
        try:
            status = getter(job.printer_name, job.spooler_job_id)
        except Exception:
            return None
        return status if isinstance(status, str) else None

    @staticmethod
    def _status_from_spooler(status: str) -> PrintJobStatus:
        try:
            return PrintJobStatus(status)
        except ValueError:
            return PrintJobStatus.UNKNOWN

    def _apply_spooler_status(self, job: PrintJob, status: str) -> None:
        job.status = self._status_from_spooler(status)
        job.status_message = (
            "The Windows Print Spooler did not report a recognized state for this job."
            if job.status is PrintJobStatus.UNKNOWN
            else None
        )
        can_cancel = self._can_control_spooler_job("cancel")
        can_pause = self._can_control_spooler_job("pause")
        can_resume = self._can_control_spooler_job("resume")
        job.can_cancel = status in ("queued", "printing", "paused") and can_cancel
        job.can_pause = status in ("queued", "printing") and can_pause
        job.can_resume = status == "paused" and can_resume
        if (
            (status in ("queued", "printing", "paused") and not job.can_cancel)
            or (status in ("queued", "printing") and not job.can_pause)
            or (status == "paused" and not job.can_resume)
        ):
            job.status_message = "Some controls are unavailable for this Windows print job."

    def _can_control_spooler_job(self, action: str) -> bool:
        checker = getattr(self._adapter, "can_control_spooler_job", None)
        if callable(checker):
            return bool(checker(action))
        return callable(getattr(self._adapter, f"{action}_spooler_job", None))

    def _persist_queue_job(self, job: PrintJob) -> None:
        self._store.save_queue_job(job)

    def _mark_spooler_submission(
        self,
        job_id: str,
        spooler_job_id: int | None,
    ) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job.spooler_job_id = spooler_job_id
            job.submitted_at = datetime.now().astimezone().isoformat()
            job.status_message = None
            self._persist_queue_job(job)

    def _close_adapter(self) -> None:
        close_adapter = getattr(self._adapter, "close", None)
        if callable(close_adapter):
            try:
                close_adapter()
            except Exception:
                pass

    def _validate_settings(self, settings: PrintSettings) -> str:
        if not is_valid_copy_count(settings.copies):
            raise AgentError(
                "INVALID_PRINT_SETTINGS",
                "The number of copies must be a whole number from 1 to 99.",
                400,
            )
        try:
            capabilities = self._printer_service.get_capabilities(
                settings.printer_name,
                settings.paper_size_id,
                settings.media_type_id,
            )
            width = float(settings.width_mm)
            height = float(settings.height_mm)
            preview.validate_page_margins(settings.margins, width, height)
            FitMode(settings.fit_mode)
            RenderingIntent(settings.rendering_intent)
            valid_dimensions = math.isfinite(width) and math.isfinite(height) and width > 0 and height > 0
        except AgentError:
            raise
        except (AttributeError, TypeError, ValueError, OverflowError) as error:
            raise AgentError(
                "INVALID_PRINT_SETTINGS",
                "The print settings are invalid.",
                400,
            ) from error

        paper = next(
            (item for item in capabilities.paper_sizes if item.id == settings.paper_size_id),
            None,
        )
        supported = (
            valid_dimensions
            and paper is not None
            and paper.width_mm is not None
            and paper.height_mm is not None
            and (
                (width == paper.width_mm and height == paper.height_mm)
                or (width == paper.height_mm and height == paper.width_mm)
            )
            and any(item.id == settings.media_type_id for item in capabilities.media_types)
            and any(item.id == settings.quality_id for item in capabilities.quality_levels)
            and borderless_selection_supported(capabilities, settings)
            and high_speed_selection_supported(capabilities, settings)
            and color_mode_selection_supported(capabilities, settings)
            and settings.color_owner is ColorOwner.DRIVER
            and ColorOwner.DRIVER in capabilities.color_owners
        )
        if not supported:
            if (
                settings.high_speed is not None
                and not high_speed_selection_supported(capabilities, settings)
            ):
                message = (
                    "High speed / bidirectional printing is not supported for the selected paper and media."
                )
            elif (
                settings.color_mode_id is not None
                and not color_mode_selection_supported(capabilities, settings)
            ):
                message = (
                    "The selected color mode is not supported for the selected paper and media."
                )
            elif (
                settings.borderless
                or settings.borderless_expansion_id is not None
                or settings.borderless_expansion_mm is not None
            ):
                message = (
                    "Borderless printing or its expansion is not supported for the selected paper and media."
                )
            else:
                message = "One or more selected settings are not supported by this printer."
            raise AgentError(
                "UNSUPPORTED_PRINT_SETTINGS",
                message,
                400,
            )
        return paper.label

    def get_hard_margins(self, settings: PrintSettings) -> PageMargins | None:
        getter = getattr(self._adapter, "get_hard_margins", None)
        return getter(settings) if callable(getter) else None

    def _run_job(
        self,
        job_id: str,
        image_paths: list[Path],
        settings: PrintSettings,
        cancelled: threading.Event,
        ready: threading.Event,
        photos: list[PrintPhoto],
        sheet: SheetLayout | None,
    ) -> None:
        ready.wait()
        submission_started = False
        try:
            if not self._wait_until_resumed(job_id, cancelled):
                terminal_status = PrintJobStatus.CANCELLED
            else:
                terminal_status = None
            with self._lock:
                job = self._jobs[job_id]
                if terminal_status is not None or cancelled.is_set():
                    terminal_status = PrintJobStatus.CANCELLED
                else:
                    job.status = PrintJobStatus.PRINTING
                    job.can_cancel = True

            if terminal_status is None:
                dpi = self._adapter.get_resolution(settings)
                if cancelled.is_set():
                    terminal_status = PrintJobStatus.CANCELLED
                else:
                    if sheet is None:
                        with Image.open(image_paths[0]) as source:
                            page = (
                                preview.compose_print_page(source, settings, dpi)
                                if photos[0].crop is None
                                else preview.compose_print_page(source, settings, dpi, photos[0].crop)
                            )
                        pages = [page]
                    else:
                        photo_width_mm, photo_height_mm = preview.get_photo_size(sheet.photo_size_id)
                        layout = preview.calculate_n_up_layout(
                            paper_width_mm=settings.width_mm,
                            paper_height_mm=settings.height_mm,
                            paper_size_id=settings.paper_size_id,
                            photo_width_mm=photo_width_mm,
                            photo_height_mm=photo_height_mm,
                            photo_count=len(photos),
                            photos_per_sheet=sheet.photos_per_page,
                            orientation="landscape" if settings.width_mm > settings.height_mm else "portrait",
                            margins=settings.margins,
                        )
                        preview.validate_n_up_render_bounds(layout, dpi)
                        sources = []
                        source_sizes = []
                        try:
                            for image_path, photo in zip(image_paths, photos):
                                with Image.open(image_path) as image:
                                    source, source_size = preview.prepare_n_up_source(
                                        image,
                                        photo.crop,
                                        photo.crop_aspect_ratio,
                                        sheet.photo_size_id,
                                        dpi,
                                    )
                                sources.append(source)
                                source_sizes.append(source_size)
                            pages = preview.compose_n_up_pages(
                                sources,
                                settings,
                                dpi,
                                layout,
                                sheet,
                                source_sizes,
                            )
                        finally:
                            for source in sources:
                                source.close()
                    if cancelled.is_set():
                        terminal_status = PrintJobStatus.CANCELLED
                    else:
                        if not self._wait_until_resumed(job_id, cancelled):
                            terminal_status = PrintJobStatus.CANCELLED
                        with self._lock:
                            if terminal_status is not None or cancelled.is_set():
                                terminal_status = PrintJobStatus.CANCELLED
                            else:
                                self._jobs[job_id].can_cancel = bool(
                                    getattr(self._adapter, "can_cancel", True)
                                )
                                self._submission_started.add(job_id)
                                submission_started = True
                                terminal_status = None
                        if terminal_status is None:
                            submit_pages = getattr(self._adapter, "submit_pages", None)
                            tracked_submit_pages = getattr(
                                self._adapter,
                                "submit_pages_with_job_id",
                                None,
                            )
                            if callable(tracked_submit_pages):
                                tracked_submit_pages(
                                    pages,
                                    settings,
                                    lambda value: self._update_progress(job_id, value),
                                    cancelled,
                                    lambda spooler_job_id: self._mark_spooler_submission(
                                        job_id,
                                        spooler_job_id,
                                    ),
                                )
                            elif callable(submit_pages):
                                submit_pages(
                                    pages,
                                    settings,
                                    lambda value: self._update_progress(job_id, value),
                                    cancelled,
                                )
                            else:
                                self._adapter.submit(
                                    pages[0],
                                    settings,
                                    lambda value: self._update_progress(job_id, value),
                                    cancelled,
                                )
                            with self._lock:
                                self._jobs[job_id].can_cancel = False
                            terminal_status = (
                                PrintJobStatus.UNKNOWN
                                if self._jobs[job_id].submitted_at is not None
                                else PrintJobStatus.COMPLETED
                            )
            error_message = None
        except Exception as error:
            if isinstance(error, AgentError) and error.code == "PRINT_CANCELLED":
                terminal_status = PrintJobStatus.CANCELLED
                error_message = None
            elif cancelled.is_set() and not submission_started:
                terminal_status = PrintJobStatus.CANCELLED
                error_message = None
            else:
                terminal_status = PrintJobStatus.FAILED
                error_message = (
                    error.message
                    if isinstance(error, AgentError)
                    else "The printer could not complete this job."
                )
        finally:
            self._close_adapter()
            with self._lock:
                self._submission_started.discard(job_id)
        self._finish_job(job_id, terminal_status, error_message)

    def _wait_until_resumed(self, job_id: str, cancelled: threading.Event) -> bool:
        resumed = self._resume_events[job_id]
        while not resumed.wait(0.1):
            if cancelled.is_set():
                return False
        return not cancelled.is_set()

    def _update_progress(self, job_id: str, value: int) -> None:
        try:
            progress = float(value)
        except (TypeError, ValueError):
            return
        if not math.isfinite(progress):
            return
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None and job.status is PrintJobStatus.PRINTING:
                job.progress_percent = min(99, max(0, progress))

    def _finish_job(
        self,
        job_id: str,
        status: PrintJobStatus,
        error_message: str | None,
    ) -> None:
        with self._lock:
            job = self._jobs[job_id]
            if job.status in (
                PrintJobStatus.COMPLETED,
                PrintJobStatus.FAILED,
                PrintJobStatus.CANCELLED,
            ):
                return
            if (
                status is PrintJobStatus.UNKNOWN
                and job.id in self._controlled_job_ids
            ):
                status = job.status
            job.can_cancel = False
            image_file_name, settings, paper_name, _crop = self._job_details[job_id]

        try:
            self._store.add_print_log(
                PrintLogEntry(
                    datetime.now().astimezone().isoformat(),
                    image_file_name,
                    settings.printer_name,
                    paper_name,
                    None,
                    status,
                )
            )
        except Exception:
            persistence_error = "The job ended, but its local print history could not be saved."
            with self._lock:
                self._log_persistence_failures[job_id] = persistence_error
            error_message = (
                persistence_error
                if error_message is None
                else f"{error_message} {persistence_error}"
            )

        with self._lock:
            job = self._jobs[job_id]
            if (
                status is PrintJobStatus.UNKNOWN
                and job.id in self._controlled_job_ids
            ):
                status = job.status
            job.status = status
            job.error_message = error_message
            job.progress_percent = 100 if status is PrintJobStatus.COMPLETED else job.progress_percent
            job.can_cancel = False
            job.can_pause = False
            job.can_resume = False
            if status is PrintJobStatus.UNKNOWN and job.submitted_at is not None:
                job.status_message = (
                    "Submitted to the Windows Print Spooler; final completion was not confirmed."
                )
            try:
                self._persist_queue_job(job)
            except Exception:
                persistence_error = "The job ended, but its queue status could not be saved."
                previous_error = self._log_persistence_failures.get(job_id)
                self._log_persistence_failures[job_id] = (
                    persistence_error
                    if previous_error is None
                    else f"{previous_error} {persistence_error}"
                )
                job.status_message = persistence_error
                job.error_message = (
                    persistence_error
                    if job.error_message is None
                    else f"{job.error_message} {persistence_error}"
                )
            self._active_job_id = None
            self._cancel_events.pop(job_id, None)
            self._resume_events.pop(job_id, None)
