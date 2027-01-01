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
    """Runs no more than one queued or printing job per agent process."""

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
                if active.status in (PrintJobStatus.QUEUED, PrintJobStatus.PRINTING):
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
        job = PrintJob(job_id, PrintJobStatus.QUEUED, 0, True)
        cancelled = threading.Event()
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
                if active.status in (PrintJobStatus.QUEUED, PrintJobStatus.PRINTING):
                    raise AgentError(
                        "JOB_ALREADY_ACTIVE",
                        "A print job is already queued or printing.",
                        409,
                    )
            self._jobs[job_id] = job
            self._cancel_events[job_id] = cancelled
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
            if (
                job_id is not None
                and self._jobs[job_id].can_cancel
            ):
                self._cancel_events[job_id].set()
        if worker is not None and worker is not threading.current_thread():
            worker.join()
        self._close_adapter()
        with self._lock:
            if self._log_persistence_failures:
                raise AgentError(
                    "JOB_LOG_PERSISTENCE_FAILED",
                    "A terminal print-job log could not be saved to local history.",
                    503,
                )

    def get(self, job_id: str) -> PrintJob:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise AgentError("JOB_NOT_FOUND", "Print job was not found.", 404)
            return replace(job)

    def cancel(self, job_id: str) -> PrintJob:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise AgentError("JOB_NOT_FOUND", "Print job was not found.", 404)
            if (
                job.status in (PrintJobStatus.QUEUED, PrintJobStatus.PRINTING)
                and job.can_cancel
            ):
                self._cancel_events[job_id].set()
            return replace(job)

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
            with self._lock:
                job = self._jobs[job_id]
                if cancelled.is_set():
                    terminal_status = PrintJobStatus.CANCELLED
                else:
                    job.status = PrintJobStatus.PRINTING
                    job.can_cancel = True
                    terminal_status = None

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
                        try:
                            for image_path, photo in zip(image_paths, photos):
                                with Image.open(image_path) as image:
                                    source = ImageOps.exif_transpose(image).copy()
                                if photo.crop is not None:
                                    source = source.crop(preview.validate_crop(photo.crop, source.size))
                                sources.append(source)
                            pages = preview.compose_n_up_pages(sources, settings, dpi, layout, sheet)
                        finally:
                            for source in sources:
                                source.close()
                    if cancelled.is_set():
                        terminal_status = PrintJobStatus.CANCELLED
                    else:
                        with self._lock:
                            if cancelled.is_set():
                                terminal_status = PrintJobStatus.CANCELLED
                            else:
                                self._jobs[job_id].can_cancel = bool(
                                    getattr(self._adapter, "can_cancel", True)
                                )
                                submission_started = True
                                terminal_status = None
                        if terminal_status is None:
                            submit_pages = getattr(self._adapter, "submit_pages", None)
                            if callable(submit_pages):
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
                            terminal_status = PrintJobStatus.COMPLETED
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
        self._finish_job(job_id, terminal_status, error_message)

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
            job.status = status
            job.error_message = error_message
            job.progress_percent = 100 if status is PrintJobStatus.COMPLETED else job.progress_percent
            job.can_cancel = False
            self._active_job_id = None
            self._cancel_events.pop(job_id, None)
