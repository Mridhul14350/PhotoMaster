"""Page-facing Local API routes."""

import json
import math
from typing import Any
from urllib.parse import unquote

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..application import AgentApplication
from ..errors import AgentError
from ..images import MAX_FILE_BYTES
from ..models import (
    ColorOwner,
    CropRect,
    FitMode,
    OrientationMode,
    PageMargins,
    PrintSettings,
    PrintPhoto,
    SheetLayout,
    RenderingIntent,
    is_valid_copy_count,
)
from ..printers.base import (
    color_mode_selection_supported,
    high_speed_selection_supported,
)
from ..imaging.preview import validate_page_margins


def _error(code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message}},
    )


def _object(value: Any, message: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise AgentError("INVALID_REQUEST_BODY", message, 400)
    return value


async def _json_body(request: Request) -> Any:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise AgentError("INVALID_REQUEST_BODY", "A JSON request body is required.", 400)
    try:
        return json.loads(await request.body())
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise AgentError("INVALID_REQUEST_BODY", "The JSON request body is invalid.", 400) from None


def _parse_settings(value: Any) -> PrintSettings:
    message = "The print settings are invalid."
    payload = _object(value, message)
    required = {
        "printerName",
        "paperSizeId",
        "widthMm",
        "heightMm",
        "fitMode",
        "mediaTypeId",
        "qualityId",
        "borderless",
        "profileId",
        "renderingIntent",
        "colorOwner",
    }
    expansion_fields = {"borderlessExpansionId", "borderlessExpansionMm"}
    high_speed_fields = {"highSpeed"}
    color_mode_fields = {"colorModeId"}
    margin_fields = {"margins"}
    orientation_fields = {"orientationMode"}
    copies_fields = {"copies"}
    optional = (
        expansion_fields
        | high_speed_fields
        | color_mode_fields
        | margin_fields
        | orientation_fields
        | copies_fields
    )
    if not required.issubset(payload) or set(payload) - required - optional:
        raise AgentError("INVALID_PRINT_SETTINGS", message, 400)

    text_fields = ("printerName", "paperSizeId", "mediaTypeId", "qualityId")
    if any(not isinstance(payload[field], str) or not payload[field] for field in text_fields):
        raise AgentError("INVALID_PRINT_SETTINGS", message, 400)
    width = payload["widthMm"]
    height = payload["heightMm"]
    if (
        isinstance(width, bool)
        or not isinstance(width, (int, float))
        or not math.isfinite(width)
        or width <= 0
        or isinstance(height, bool)
        or not isinstance(height, (int, float))
        or not math.isfinite(height)
        or height <= 0
    ):
        raise AgentError("INVALID_PRINT_SETTINGS", message, 400)
    if not isinstance(payload["borderless"], bool):
        raise AgentError("INVALID_PRINT_SETTINGS", message, 400)
    copies = payload.get("copies", 1)
    if not is_valid_copy_count(copies):
        raise AgentError("INVALID_PRINT_SETTINGS", message, 400)
    high_speed = payload.get("highSpeed")
    if high_speed is not None and not isinstance(high_speed, bool):
        raise AgentError("INVALID_PRINT_SETTINGS", message, 400)
    color_mode_id = payload.get("colorModeId")
    if color_mode_id is not None and (
        not isinstance(color_mode_id, str) or not color_mode_id
    ):
        raise AgentError("INVALID_PRINT_SETTINGS", message, 400)
    expansion_id = payload.get("borderlessExpansionId")
    expansion_mm = payload.get("borderlessExpansionMm")
    if (
        (expansion_id is not None and (not isinstance(expansion_id, str) or not expansion_id))
        or (
            expansion_mm is not None
            and (
                isinstance(expansion_mm, bool)
                or not isinstance(expansion_mm, (int, float))
                or not math.isfinite(expansion_mm)
                or expansion_mm <= 0
            )
        )
        or ((expansion_id is None) != (expansion_mm is None))
    ):
        raise AgentError("INVALID_PRINT_SETTINGS", message, 400)
    profile_id = payload["profileId"]
    if profile_id is not None and not isinstance(profile_id, str):
        raise AgentError("INVALID_PRINT_SETTINGS", message, 400)
    try:
        fit_mode = FitMode(payload["fitMode"])
        rendering_intent = RenderingIntent(payload["renderingIntent"])
        color_owner = ColorOwner(payload["colorOwner"])
        orientation_mode = (
            OrientationMode(payload["orientationMode"])
            if payload.get("orientationMode") is not None
            else None
        )
    except (TypeError, ValueError):
        raise AgentError("INVALID_PRINT_SETTINGS", message, 400) from None
    margin_payload = payload.get("margins")
    if "margins" not in payload:
        margins = PageMargins()
    else:
        if (
            not isinstance(margin_payload, dict)
            or set(margin_payload) != {"topMm", "rightMm", "bottomMm", "leftMm"}
            or any(
                isinstance(value, bool) or not isinstance(value, (int, float))
                for value in margin_payload.values()
            )
        ):
            raise AgentError("INVALID_PRINT_SETTINGS", message, 400)
        margins = PageMargins(
            top_mm=float(margin_payload["topMm"]),
            right_mm=float(margin_payload["rightMm"]),
            bottom_mm=float(margin_payload["bottomMm"]),
            left_mm=float(margin_payload["leftMm"]),
        )
        try:
            validate_page_margins(margins, float(width), float(height))
        except AgentError as error:
            raise AgentError("INVALID_PRINT_SETTINGS", message, 400) from error
    return PrintSettings(
        payload["printerName"],
        payload["paperSizeId"],
        float(width),
        float(height),
        fit_mode,
        payload["mediaTypeId"],
        payload["qualityId"],
        payload["borderless"],
        profile_id,
        rendering_intent,
        color_owner,
        expansion_id,
        float(expansion_mm) if expansion_mm is not None else None,
        high_speed,
        color_mode_id,
        margins,
        orientation_mode,
        copies,
    )


async def _get_hard_margins(
    application: AgentApplication,
    settings: PrintSettings,
) -> PageMargins | None:
    getter = getattr(application.jobs, "get_hard_margins", None)
    if not callable(getter):
        return None
    return await run_in_threadpool(getter, settings)


def _parse_crop(value: Any) -> CropRect | None:
    if value is None:
        return None
    message = "The crop rectangle is invalid."
    payload = _object(value, message)
    if set(payload) != {"x", "y", "width", "height"}:
        raise AgentError("INVALID_CROP", message, 400)
    numbers = (payload["x"], payload["y"], payload["width"], payload["height"])
    if any(
        isinstance(number, bool)
        or not isinstance(number, (int, float))
        or not math.isfinite(number)
        for number in numbers
    ):
        raise AgentError("INVALID_CROP", message, 400)
    return CropRect(*(float(number) for number in numbers))


def _parse_crop_aspect_ratio(value: Any) -> float | None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise AgentError("INVALID_CROP", "The crop aspect ratio must be a positive number.", 400)
    return float(value)


def _parse_photos(value: Any) -> list[PrintPhoto]:
    if not isinstance(value, list) or not value or len(value) > 100:
        raise AgentError("INVALID_BATCH", "Select between 1 and 100 photos.", 400)
    photos = []
    for item in value:
        payload = _object(item, "The photo batch is invalid.")
        if set(payload) not in (
            {"imageId"},
            {"imageId", "crop"},
            {"imageId", "cropAspectRatio"},
            {"imageId", "crop", "cropAspectRatio"},
        ):
            raise AgentError("INVALID_BATCH", "The photo batch is invalid.", 400)
        image_id = payload["imageId"]
        if not isinstance(image_id, str) or not image_id:
            raise AgentError("INVALID_BATCH", "The photo batch is invalid.", 400)
        ratio = (
            _parse_crop_aspect_ratio(payload["cropAspectRatio"])
            if "cropAspectRatio" in payload
            else None
        )
        photos.append(PrintPhoto(image_id, _parse_crop(payload.get("crop")), ratio))
    return photos


def _parse_sheet(value: Any) -> SheetLayout:
    payload = _object(value, "The sheet layout is invalid.")
    if set(payload) not in ({"photoSizeId"}, {"photoSizeId", "photosPerPage"}):
        raise AgentError("INVALID_SHEET_LAYOUT", "The sheet layout is invalid.", 400)
    photo_size_id = payload["photoSizeId"]
    photos_per_page = payload.get("photosPerPage")
    if not isinstance(photo_size_id, str) or not photo_size_id:
        raise AgentError("INVALID_SHEET_LAYOUT", "The sheet layout is invalid.", 400)
    if photos_per_page is not None and (
        isinstance(photos_per_page, bool)
        or not isinstance(photos_per_page, int)
        or photos_per_page < 1
    ):
        raise AgentError("INVALID_SHEET_LAYOUT", "The sheet layout is invalid.", 400)
    return SheetLayout(photo_size_id, photos_per_page)


async def _validate_preview_settings(
    application: AgentApplication,
    settings: PrintSettings,
) -> None:
    if settings.high_speed is None and settings.color_mode_id is None:
        return
    capabilities = await run_in_threadpool(
        application.printers.get_capabilities,
        settings.printer_name,
        settings.paper_size_id,
        settings.media_type_id,
    )
    if (
        settings.high_speed is not None
        and not high_speed_selection_supported(capabilities, settings)
    ):
        raise AgentError(
            "UNSUPPORTED_PRINT_SETTINGS",
            "High speed / bidirectional printing is not supported for the selected paper and media.",
            400,
        )
    if not color_mode_selection_supported(capabilities, settings):
        raise AgentError(
            "UNSUPPORTED_PRINT_SETTINGS",
            "The selected color mode is not supported for the selected paper and media.",
            400,
        )


def create_router(application: AgentApplication) -> APIRouter:
    router = APIRouter()

    @router.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @router.post("/api/images")
    async def upload_image(request: Request) -> JSONResponse:
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/octet-stream":
            raise AgentError(
                "INVALID_IMAGE_UPLOAD",
                "The photo upload must use application/octet-stream.",
                400,
            )
        encoded_name = request.headers.get("x-photo-filename")
        if not encoded_name:
            raise AgentError("INVALID_IMAGE_UPLOAD", "A photo filename is required.", 400)
        try:
            file_name = unquote(encoded_name, errors="strict")
        except UnicodeDecodeError:
            raise AgentError("INVALID_IMAGE_UPLOAD", "The photo filename is invalid.", 400) from None
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                declared_length = int(content_length)
            except ValueError:
                raise AgentError("INVALID_IMAGE_UPLOAD", "The photo upload size is invalid.", 400) from None
            if declared_length < 0:
                raise AgentError("INVALID_IMAGE_UPLOAD", "The photo upload size is invalid.", 400)
            if declared_length > MAX_FILE_BYTES:
                raise AgentError(
                    "IMAGE_TOO_LARGE",
                    "The selected image exceeds the file size limit.",
                    413,
                )
        content = await request.body()
        metadata = await run_in_threadpool(
            application.images.open_uploaded_image,
            file_name,
            content,
        )
        return JSONResponse({"id": metadata.id})

    @router.get("/api/images/{image_id:path}")
    async def image_metadata(image_id: str) -> dict[str, Any]:
        metadata = await run_in_threadpool(application.images.get_metadata, image_id)
        return metadata.to_dict()

    @router.get("/api/photo-sizes")
    async def photo_sizes() -> list[dict[str, Any]]:
        from ..imaging.preview import PHOTO_SIZES

        labels = {
            "35x45": "35 × 45 mm",
            "50x70": "50 × 70 mm",
            "33x48": "33 × 48 mm",
            "51x51": "51 × 51 mm",
            "2x2": "2 × 2 in (50.8 × 50.8 mm)",
        }
        return [
            {"id": key, "label": labels[key], "widthMm": width, "heightMm": height}
            for key, (width, height) in PHOTO_SIZES.items()
        ]

    @router.post("/api/images/{image_id:path}/preview")
    async def preview(image_id: str, request: Request) -> dict[str, Any]:
        payload = _object(await _json_body(request), "The preview request is invalid.")
        if set(payload) == {"settings", "softProof", "photos", "sheet"} and isinstance(
            payload["softProof"], bool
        ):
            photos = _parse_photos(payload["photos"])
            settings = _parse_settings(payload["settings"])
            sheet = _parse_sheet(payload["sheet"])
            await _validate_preview_settings(application, settings)
            effective_settings = await run_in_threadpool(
                application.previews.resolve_settings_for_sheet,
                settings,
                sheet,
                len(photos),
            )
            hard_margins = await _get_hard_margins(application, effective_settings)
            result = await run_in_threadpool(
                application.previews.render_sheet,
                photos,
                settings,
                payload["softProof"],
                sheet,
                **({"hard_margins_mm": hard_margins} if hard_margins is not None else {}),
            )
            return result.to_dict()
        if (
            set(payload) not in (
                {"settings", "softProof"},
                {"settings", "softProof", "crop"},
                {"settings", "softProof", "cropAspectRatio"},
                {"settings", "softProof", "crop", "cropAspectRatio"},
            )
            or not isinstance(payload["softProof"], bool)
        ):
            raise AgentError("INVALID_PREVIEW_REQUEST", "The preview request is invalid.", 400)
        settings = _parse_settings(payload["settings"])
        crop = _parse_crop(payload.get("crop"))
        crop_aspect_ratio = (
            _parse_crop_aspect_ratio(payload["cropAspectRatio"])
            if "cropAspectRatio" in payload
            else None
        )
        await _validate_preview_settings(application, settings)
        effective_settings = await run_in_threadpool(
            application.previews.resolve_settings_for_image,
            image_id,
            settings,
            crop,
            crop_aspect_ratio,
        )
        hard_margins = await _get_hard_margins(application, effective_settings)
        preview_arguments = (image_id, settings, payload["softProof"])
        result = await run_in_threadpool(
            application.previews.render,
            *preview_arguments,
            crop,
            crop_aspect_ratio,
            **({"hard_margins_mm": hard_margins} if hard_margins is not None else {}),
        )
        return result.to_dict()

    @router.get("/api/printers")
    async def list_printers() -> list[dict[str, Any]]:
        printers = await run_in_threadpool(application.printers.list_printers)
        return [printer.to_dict() for printer in printers]

    @router.get("/api/printers/{printer_name:path}/capabilities")
    async def printer_capabilities(
        printer_name: str,
        paper_size_id: str | None = Query(default=None, alias="paperSizeId"),
        media_type_id: str | None = Query(default=None, alias="mediaTypeId"),
    ) -> dict[str, Any]:
        if (
            (paper_size_id is None) != (media_type_id is None)
            or (
                paper_size_id is not None
                and (not paper_size_id or not media_type_id)
            )
        ):
            raise AgentError(
                "INVALID_CAPABILITY_CONTEXT",
                "A paper size and media type must both be selected.",
                400,
            )
        capabilities = await run_in_threadpool(
            application.printers.get_capabilities,
            printer_name,
            paper_size_id,
            media_type_id,
        )
        return capabilities.to_dict()

    @router.get("/api/printers/{printer_name:path}/settings")
    async def get_printer_settings(printer_name: str) -> dict[str, Any]:
        settings = await run_in_threadpool(
            application.printers.get_settings,
            printer_name,
        )
        return settings.to_dict()

    @router.put("/api/printers/{printer_name:path}/settings")
    async def save_printer_settings(printer_name: str, request: Request) -> Response:
        settings = _parse_settings(await _json_body(request))
        await run_in_threadpool(
            application.printers.save_settings,
            printer_name,
            settings,
        )
        return Response(status_code=204)

    @router.get("/api/profiles")
    async def list_profiles() -> list[Any]:
        return []

    @router.post("/api/profiles")
    async def import_profile() -> JSONResponse:
        return _error(
            "PROFILE_IMPORT_NOT_IMPLEMENTED",
            "Profile import is not available in this release.",
            501,
        )

    @router.post("/api/print/jobs")
    async def create_job(request: Request) -> dict[str, Any]:
        payload = _object(await _json_body(request), "The print-job request is invalid.")
        if set(payload) == {"settings", "photos", "sheet"}:
            photos = _parse_photos(payload["photos"])
            settings = _parse_settings(payload["settings"])
            sheet = _parse_sheet(payload["sheet"])
            job = await run_in_threadpool(
                application.jobs.create,
                photos[0].image_id,
                settings,
                photos=photos,
                sheet=sheet,
            )
            return job.to_dict()
        if (
            set(payload) not in (
                {"imageId", "settings"},
                {"imageId", "settings", "crop"},
                {"imageId", "settings", "cropAspectRatio"},
                {"imageId", "settings", "crop", "cropAspectRatio"},
            )
            or not isinstance(payload["imageId"], str)
            or not payload["imageId"]
        ):
            raise AgentError("INVALID_PRINT_JOB_REQUEST", "The print-job request is invalid.", 400)
        crop = _parse_crop(payload.get("crop"))
        crop_aspect_ratio = (
            _parse_crop_aspect_ratio(payload["cropAspectRatio"])
            if "cropAspectRatio" in payload
            else None
        )
        job_arguments = (payload["imageId"], _parse_settings(payload["settings"]))
        job = await run_in_threadpool(
            application.jobs.create,
            *job_arguments,
            crop,
            crop_aspect_ratio=crop_aspect_ratio,
        )
        return job.to_dict()

    @router.get("/api/print/queue")
    async def print_queue() -> list[dict[str, Any]]:
        jobs = await run_in_threadpool(application.jobs.list_queue)
        return [job.to_dict() for job in jobs]

    @router.post("/api/print/jobs/{job_id:path}/pause")
    async def pause_job(job_id: str) -> dict[str, Any]:
        job = await run_in_threadpool(application.jobs.pause, job_id)
        return job.to_dict()

    @router.post("/api/print/jobs/{job_id:path}/resume")
    async def resume_job(job_id: str) -> dict[str, Any]:
        job = await run_in_threadpool(application.jobs.resume, job_id)
        return job.to_dict()

    @router.post("/api/print/jobs/{job_id:path}/cancel")
    async def cancel_job(job_id: str) -> dict[str, Any]:
        job = await run_in_threadpool(application.jobs.cancel, job_id)
        return job.to_dict()

    @router.get("/api/print/jobs/{job_id:path}")
    async def get_job(job_id: str) -> dict[str, Any]:
        job = await run_in_threadpool(application.jobs.get, job_id)
        return job.to_dict()

    @router.get("/api/presets")
    async def list_presets() -> list[Any]:
        return []

    @router.post("/api/presets")
    async def save_preset() -> JSONResponse:
        return _error(
            "PRESET_SAVE_NOT_IMPLEMENTED",
            "Saving presets is not available in this release.",
            501,
        )

    @router.get("/api/logs/prints")
    async def print_logs() -> list[dict[str, Any]]:
        entries = await run_in_threadpool(application.state_store.list_print_logs)
        return [entry.to_dict() for entry in entries]

    return router
