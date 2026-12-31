"""Page-facing Local API routes."""

import json
import math
from typing import Any
from urllib.parse import unquote

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..application import AgentApplication
from ..errors import AgentError
from ..images import MAX_FILE_BYTES
from ..models import (
    ColorOwner,
    CropRect,
    FitMode,
    PrintSettings,
    RenderingIntent,
)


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
    if set(payload) != required:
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
    profile_id = payload["profileId"]
    if profile_id is not None and not isinstance(profile_id, str):
        raise AgentError("INVALID_PRINT_SETTINGS", message, 400)
    try:
        fit_mode = FitMode(payload["fitMode"])
        rendering_intent = RenderingIntent(payload["renderingIntent"])
        color_owner = ColorOwner(payload["colorOwner"])
    except (TypeError, ValueError):
        raise AgentError("INVALID_PRINT_SETTINGS", message, 400) from None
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
    )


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

    @router.post("/api/images/{image_id:path}/preview")
    async def preview(image_id: str, request: Request) -> dict[str, Any]:
        payload = _object(await _json_body(request), "The preview request is invalid.")
        if (
            set(payload) not in ({"settings", "softProof"}, {"settings", "softProof", "crop"})
            or not isinstance(payload["softProof"], bool)
        ):
            raise AgentError("INVALID_PREVIEW_REQUEST", "The preview request is invalid.", 400)
        settings = _parse_settings(payload["settings"])
        crop = _parse_crop(payload.get("crop"))
        preview_arguments = (image_id, settings, payload["softProof"])
        result = await run_in_threadpool(
            application.previews.render,
            *preview_arguments,
            *(() if crop is None else (crop,)),
        )
        return result.to_dict()

    @router.get("/api/printers")
    async def list_printers() -> list[dict[str, Any]]:
        printers = await run_in_threadpool(application.printers.list_printers)
        return [printer.to_dict() for printer in printers]

    @router.get("/api/printers/{printer_name:path}/capabilities")
    async def printer_capabilities(printer_name: str) -> dict[str, Any]:
        capabilities = await run_in_threadpool(
            application.printers.get_capabilities,
            printer_name,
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
        if (
            set(payload) not in ({"imageId", "settings"}, {"imageId", "settings", "crop"})
            or not isinstance(payload["imageId"], str)
            or not payload["imageId"]
        ):
            raise AgentError("INVALID_PRINT_JOB_REQUEST", "The print-job request is invalid.", 400)
        crop = _parse_crop(payload.get("crop"))
        job_arguments = (payload["imageId"], _parse_settings(payload["settings"]))
        job = await run_in_threadpool(
            application.jobs.create,
            *job_arguments,
            *(() if crop is None else (crop,)),
        )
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
