"""Physical page composition and full-sheet local preview rendering."""

import base64
import hashlib
import io
import json
import math

from PIL import Image, ImageOps

from ..errors import AgentError
from ..images import ImageStore
from ..models import FitMode, PreviewResult, PrintSettings


_MM_PER_INCH = 25.4
_PREVIEW_MAX_EDGE = 1600
_PREVIEW_DPI = 300
_MAX_LAYOUT_EDGE = 20_000
_MAX_LAYOUT_PIXELS = 100_000_000


def compose_print_page(
    image: Image.Image,
    settings: PrintSettings,
    dpi: tuple[int, int],
) -> Image.Image:
    _page_layout(image.size, settings, dpi)
    oriented = ImageOps.exif_transpose(image)
    page_width, page_height, target_width, target_height, ppi = _page_layout(
        oriented.size,
        settings,
        dpi,
    )
    mode = FitMode(settings.fit_mode)
    rgb = _to_rgb(oriented)

    if mode is FitMode.FILL:
        page = ImageOps.fit(
            rgb,
            (page_width, page_height),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )
    else:
        resized = rgb.resize(
            (target_width, target_height),
            resample=Image.Resampling.LANCZOS,
        )
        page = Image.new("RGB", (page_width, page_height), "white")
        page.paste(
            resized,
            ((page_width - target_width) // 2, (page_height - target_height) // 2),
        )
    page.info["ppi"] = ppi
    return page


class PreviewRenderer:
    def __init__(self, image_store: ImageStore) -> None:
        self._image_store = image_store

    def render(
        self,
        image_id: str,
        settings: PrintSettings,
        soft_proof: bool,
    ) -> PreviewResult:
        path = self._image_store.get_local_path(image_id)
        dpi = _preview_dpi(settings)
        try:
            with Image.open(path) as image:
                page = compose_print_page(image, settings, dpi)
        except AgentError:
            raise
        except (OSError, ValueError, TypeError) as error:
            raise AgentError(
                "INVALID_IMAGE",
                "The selected image is no longer available for preview.",
                400,
            ) from error

        ppi = page.info.pop("ppi")
        page.thumbnail((_PREVIEW_MAX_EDGE, _PREVIEW_MAX_EDGE), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        page.save(output, format="PNG")

        canonical_settings = json.dumps(
            settings.to_dict(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        warning = (
            "ICC soft proof was requested but not applied; color is managed by the printer driver."
            if soft_proof
            else "This preview is not ICC-proofed; color is managed by the printer driver."
        )
        return PreviewResult(
            preview_data_url="data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii"),
            ppi=ppi,
            gamut_warnings=[],
            warnings=[warning],
            settings_revision=hashlib.sha256(canonical_settings).hexdigest(),
            soft_proof_applied=False,
        )


def _page_layout(
    image_size: tuple[int, int],
    settings: PrintSettings,
    dpi: tuple[int, int],
) -> tuple[int, int, int, int, float]:
    try:
        paper_width_mm = float(settings.width_mm)
        paper_height_mm = float(settings.height_mm)
        dpi_x, dpi_y = float(dpi[0]), float(dpi[1])
        fit_mode = FitMode(settings.fit_mode)
    except (AttributeError, IndexError, TypeError, ValueError) as error:
        raise AgentError("INVALID_PRINT_SETTINGS", "The print page settings are invalid.", 400) from error

    if (
        not math.isfinite(paper_width_mm)
        or not math.isfinite(paper_height_mm)
        or not math.isfinite(dpi_x)
        or not math.isfinite(dpi_y)
        or paper_width_mm <= 0
        or paper_height_mm <= 0
        or dpi_x <= 0
        or dpi_y <= 0
        or image_size[0] <= 0
        or image_size[1] <= 0
    ):
        raise AgentError("INVALID_PRINT_SETTINGS", "The print page settings are invalid.", 400)

    paper_width_in = paper_width_mm / _MM_PER_INCH
    paper_height_in = paper_height_mm / _MM_PER_INCH
    page_width_px = paper_width_in * dpi_x
    page_height_px = paper_height_in * dpi_y
    if (
        not math.isfinite(page_width_px)
        or not math.isfinite(page_height_px)
        or page_width_px > _MAX_LAYOUT_EDGE
        or page_height_px > _MAX_LAYOUT_EDGE
    ):
        raise AgentError(
            "PRINT_LAYOUT_TOO_LARGE",
            "The selected paper layout exceeds the supported render size.",
            413,
        )
    page_width = max(1, round(page_width_px))
    page_height = max(1, round(page_height_px))
    if (
        max(page_width, page_height) > _MAX_LAYOUT_EDGE
        or page_width * page_height > _MAX_LAYOUT_PIXELS
    ):
        raise AgentError(
            "PRINT_LAYOUT_TOO_LARGE",
            "The selected paper layout exceeds the supported render size.",
            413,
        )
    width_ppi = image_size[0] / paper_width_in
    height_ppi = image_size[1] / paper_height_in
    if not math.isfinite(width_ppi) or not math.isfinite(height_ppi):
        raise AgentError("INVALID_PRINT_SETTINGS", "The print page settings are invalid.", 400)

    if fit_mode is FitMode.FIT:
        ppi = max(width_ppi, height_ppi)
        target_width = max(1, min(page_width, round(image_size[0] / ppi * dpi_x)))
        target_height = max(1, min(page_height, round(image_size[1] / ppi * dpi_y)))
    elif fit_mode is FitMode.FILL:
        ppi = min(width_ppi, height_ppi)
        target_width, target_height = page_width, page_height
    else:
        ppi = min(width_ppi, height_ppi)
        target_width, target_height = page_width, page_height
    return page_width, page_height, target_width, target_height, ppi


def _preview_dpi(settings: PrintSettings) -> tuple[int, int]:
    try:
        width_inches = float(settings.width_mm) / _MM_PER_INCH
        height_inches = float(settings.height_mm) / _MM_PER_INCH
    except (AttributeError, TypeError, ValueError) as error:
        raise AgentError("INVALID_PRINT_SETTINGS", "The print page settings are invalid.", 400) from error
    if (
        not math.isfinite(width_inches)
        or not math.isfinite(height_inches)
        or width_inches <= 0
        or height_inches <= 0
    ):
        raise AgentError("INVALID_PRINT_SETTINGS", "The print page settings are invalid.", 400)
    dpi = min(_PREVIEW_DPI, _PREVIEW_MAX_EDGE / max(width_inches, height_inches))
    if dpi < 1:
        raise AgentError(
            "PREVIEW_LAYOUT_TOO_LARGE",
            "The selected paper size is too large to preview.",
            413,
        )
    bounded_dpi = max(1, math.floor(dpi))
    return bounded_dpi, bounded_dpi


def _to_rgb(image: Image.Image) -> Image.Image:
    if image.mode in ("RGBA", "LA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, "white")
        background.alpha_composite(rgba)
        return background.convert("RGB")
    return image.convert("RGB")
