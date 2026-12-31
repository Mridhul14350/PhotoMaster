"""Local image selection and process-local image metadata."""

import io
import os
import re
import tempfile
import time
import uuid
import warnings
from pathlib import Path
from typing import Callable

from PIL import Image, ImageCms

from .errors import AgentError
from .models import ImageMetadata


MAX_FILE_BYTES = 100 * 1024 * 1024
MAX_PIXELS = 100_000_000
IMAGE_ID_TTL_SECONDS = 30 * 60
_IMAGE_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
_SUPPORTED_FORMATS = {"JPEG", "PNG", "TIFF"}
_SIXTEEN_BIT_MODES = {"I;16", "I;16B", "I;16L"}
_EIGHT_BIT_MODES = {"L", "LA", "P", "RGB", "RGBA", "CMYK", "YCbCr"}


class ImageStore:
    def __init__(
        self,
        ttl_seconds: float = IMAGE_ID_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._upload_temp = None
        self._images: dict[str, tuple[Path, ImageMetadata, float, bool]] = {}

    def open_image(self, path: Path) -> ImageMetadata:
        return self._open_image(Path(path), None, False)

    def open_uploaded_image(self, file_name: str, content: bytes) -> ImageMetadata:
        safe_name = _safe_uploaded_file_name(file_name)
        if len(content) > MAX_FILE_BYTES:
            raise AgentError(
                "IMAGE_TOO_LARGE",
                "The selected image exceeds the file size limit.",
                413,
            )
        path = self._get_upload_directory() / f"{uuid.uuid4().hex}.upload"
        stored = False
        try:
            path.write_bytes(content)
            metadata = self._open_image(path, safe_name, True)
            stored = True
            return metadata
        finally:
            if not stored:
                path.unlink(missing_ok=True)

    def close(self) -> None:
        if self._upload_temp is not None:
            self._upload_temp.cleanup()
            self._upload_temp = None

    def _get_upload_directory(self) -> Path:
        if self._upload_temp is None:
            self._upload_temp = tempfile.TemporaryDirectory(
                prefix="photomaster-print-agent-"
            )
        return Path(self._upload_temp.name)

    def _open_image(
        self,
        path: Path,
        file_name: str | None,
        uploaded: bool,
    ) -> ImageMetadata:
        source = Path(path)
        try:
            with source.open("rb") as file:
                if os.fstat(file.fileno()).st_size > MAX_FILE_BYTES:
                    raise AgentError(
                        "IMAGE_TOO_LARGE",
                        "The selected image exceeds the file size limit.",
                        413,
                    )
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", Image.DecompressionBombWarning)
                    with Image.open(file) as image:
                        if image.format not in _SUPPORTED_FORMATS:
                            raise AgentError(
                                "UNSUPPORTED_IMAGE",
                                "Choose a JPEG, PNG, or TIFF image.",
                                415,
                            )
                        width, height = image.size
                        if width <= 0 or height <= 0 or width * height > MAX_PIXELS:
                            raise AgentError(
                                "IMAGE_TOO_LARGE",
                                "The selected image exceeds the pixel limit.",
                                413,
                            )
                        image.verify()
                    file.seek(0)
                    with Image.open(file) as image:
                        if image.format not in _SUPPORTED_FORMATS:
                            raise AgentError(
                                "UNSUPPORTED_IMAGE",
                                "Choose a JPEG, PNG, or TIFF image.",
                                415,
                            )
                        width, height = image.size
                        bit_depth = _bit_depth(image)
                        if bit_depth not in (8, 16):
                            raise AgentError(
                                "UNSUPPORTED_IMAGE",
                                "Choose an 8-bit or 16-bit JPEG, PNG, or TIFF image.",
                                415,
                            )
                        if image.mode not in _EIGHT_BIT_MODES | _SIXTEEN_BIT_MODES | {"I"}:
                            raise AgentError(
                                "UNSUPPORTED_IMAGE",
                                "The selected image uses an unsupported pixel mode.",
                                415,
                            )
                        if image.getexif().get(274) in (5, 6, 7, 8):
                            width, height = height, width
                        profile_name = _profile_name(image.info.get("icc_profile"))
        except AgentError:
            raise
        except FileNotFoundError as error:
            raise AgentError(
                "IMAGE_NOT_FOUND",
                "The selected image is unavailable.",
                404,
            ) from error
        except Image.DecompressionBombError as error:
            raise AgentError("IMAGE_TOO_LARGE", "The selected image exceeds the pixel limit.", 413) from error
        except (OSError, ValueError, SyntaxError, EOFError, RuntimeError) as error:
            raise AgentError(
                "INVALID_IMAGE",
                "The selected file is not a valid supported image.",
                400,
            ) from error

        metadata = ImageMetadata(
            id=uuid.uuid4().hex,
            file_name=file_name or source.name,
            width_px=width,
            height_px=height,
            color_mode=image.mode,
            bit_depth=bit_depth,
            embedded_profile_name=profile_name,
        )
        now = self._clock()
        self._prune_expired(now)
        self._images[metadata.id] = (source, metadata, now + self._ttl_seconds, uploaded)
        return metadata

    def get_metadata(self, image_id: str) -> ImageMetadata:
        return self._get_record(image_id)[1]

    def get_local_path(self, image_id: str) -> Path:
        return self._get_record(image_id)[0]

    def _get_record(self, image_id: str) -> tuple[Path, ImageMetadata, float, bool]:
        if not isinstance(image_id, str) or not _IMAGE_ID_PATTERN.fullmatch(image_id):
            raise AgentError("IMAGE_NOT_FOUND", "The selected image was not found.", 404)
        record = self._images.get(image_id)
        if record is None:
            raise AgentError("IMAGE_NOT_FOUND", "The selected image was not found.", 404)
        if self._clock() >= record[2]:
            self._discard_record(image_id, record)
            raise AgentError("IMAGE_EXPIRED", "The selected image has expired.", 404)
        if not record[0].is_file():
            self._discard_record(image_id, record)
            raise AgentError("IMAGE_EXPIRED", "The selected image is no longer available.", 404)
        return record

    def _prune_expired(self, now: float) -> None:
        for image_id, record in tuple(self._images.items()):
            if now >= record[2]:
                self._discard_record(image_id, record)

    def _discard_record(
        self,
        image_id: str,
        record: tuple[Path, ImageMetadata, float, bool],
    ) -> None:
        self._images.pop(image_id, None)
        if record[3]:
            record[0].unlink(missing_ok=True)


def _safe_uploaded_file_name(file_name: str) -> str:
    if not isinstance(file_name, str):
        raise AgentError("INVALID_IMAGE_UPLOAD", "A photo filename is required.", 400)
    safe_name = file_name.replace("\\", "/").rsplit("/", 1)[-1]
    if (
        not safe_name
        or safe_name in {".", ".."}
        or len(safe_name) > 255
        or any(ord(character) < 32 or ord(character) == 127 for character in safe_name)
    ):
        raise AgentError("INVALID_IMAGE_UPLOAD", "The photo filename is invalid.", 400)
    return safe_name


def _bit_depth(image: Image.Image) -> int:
    if image.format == "PNG" and image.fp is not None:
        position = image.fp.tell()
        try:
            image.fp.seek(24)
            sample_bits = image.fp.read(1)
            if sample_bits:
                return sample_bits[0]
        finally:
            image.fp.seek(position)
    if image.format == "TIFF":
        bits = image.tag_v2.get(258)
        if isinstance(bits, int):
            return bits
        if isinstance(bits, tuple) and bits and len(set(bits)) == 1:
            return bits[0]
    if image.mode in _SIXTEEN_BIT_MODES or image.mode == "I":
        return 16 if image.mode in _SIXTEEN_BIT_MODES or image.format == "TIFF" else 32
    if image.mode in _EIGHT_BIT_MODES:
        return 8
    return 0


def _profile_name(profile: bytes | None) -> str | None:
    if not profile:
        return None
    try:
        description = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(profile)))
        description = description.strip()
        if (
            not description
            or "/" in description
            or "\\" in description
            or re.match(r"^[A-Za-z]:", description)
        ):
            return "Embedded ICC profile"
        return description
    except (ImageCms.PyCMSError, OSError, TypeError, ValueError):
        return "Embedded ICC profile"
