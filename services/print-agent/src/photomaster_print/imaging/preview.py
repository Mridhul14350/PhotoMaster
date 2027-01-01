"""Physical page composition and full-sheet local preview rendering."""

import base64
import hashlib
import io
import json
import math
from dataclasses import replace

from PIL import Image, ImageOps

from ..errors import AgentError
from ..images import ImageStore
from ..models import (
    CropRect,
    FitMode,
    OrientationMode,
    PageMargins,
    PreviewResult,
    PrintPhoto,
    PrintSettings,
    SheetLayout,
)


_MM_PER_INCH = 25.4
_PREVIEW_MAX_EDGE = 1600
_PREVIEW_DPI = 300
_MAX_LAYOUT_EDGE = 20_000
_MAX_LAYOUT_PIXELS = 100_000_000


def validate_page_margins(
    margins: PageMargins,
    width_mm: float,
    height_mm: float,
) -> None:
    if not isinstance(margins, PageMargins):
        raise AgentError("INVALID_PRINT_SETTINGS", "The print margins are invalid.", 400)
    values = (margins.top_mm, margins.right_mm, margins.bottom_mm, margins.left_mm)
    try:
        valid_values = all(
            not isinstance(value, bool)
            and isinstance(value, (int, float))
            and math.isfinite(value)
            and value >= 0
            for value in values
        )
        valid_page = (
            not isinstance(width_mm, bool)
            and not isinstance(height_mm, bool)
            and isinstance(width_mm, (int, float))
            and isinstance(height_mm, (int, float))
            and math.isfinite(width_mm)
            and math.isfinite(height_mm)
            and width_mm > 0
            and height_mm > 0
        )
    except (TypeError, ValueError, OverflowError):
        valid_values = valid_page = False
    if (
        not valid_values
        or not valid_page
        or float(margins.left_mm) + float(margins.right_mm) >= float(width_mm)
        or float(margins.top_mm) + float(margins.bottom_mm) >= float(height_mm)
    ):
        raise AgentError("INVALID_PRINT_SETTINGS", "The print margins are invalid.", 400)


def calculate_n_up_layout(
    *,
    paper_width_mm: float,
    paper_height_mm: float,
    paper_size_id: str,
    photo_width_mm: float,
    photo_height_mm: float,
    photo_count: int,
    photos_per_sheet: int | None = None,
    orientation: str = "auto",
    fill: str = "centred",
    margins: PageMargins | None = None,
) -> dict:
    values = (paper_width_mm, paper_height_mm, photo_width_mm, photo_height_mm)
    try:
        valid_dimensions = all(math.isfinite(float(value)) and float(value) > 0 for value in values)
    except (TypeError, ValueError, OverflowError):
        valid_dimensions = False
    if not valid_dimensions or not isinstance(paper_size_id, str):
        raise AgentError("INVALID_SHEET_LAYOUT", "The sheet layout dimensions are invalid.", 400)
    if isinstance(photo_count, bool) or not isinstance(photo_count, int) or photo_count < 1:
        raise AgentError("INVALID_SHEET_LAYOUT", "The sheet photo count is invalid.", 400)
    if photos_per_sheet is not None and (
        isinstance(photos_per_sheet, bool)
        or not isinstance(photos_per_sheet, int)
        or photos_per_sheet < 1
    ):
        raise AgentError("INVALID_SHEET_LAYOUT", "The sheet photo count is invalid.", 400)
    if orientation not in ("auto", "portrait", "landscape") or fill not in ("centred", "corner"):
        raise AgentError("INVALID_SHEET_LAYOUT", "The sheet layout options are invalid.", 400)
    page_margins = margins if margins is not None else PageMargins()
    validate_page_margins(page_margins, float(paper_width_mm), float(paper_height_mm))

    style = {
        "4x6": "edge-to-edge",
        "5x7": "cut-marks",
        "a4": "cut-marks",
        "letter": "cut-marks",
    }.get(paper_size_id.casefold(), "cut-marks")
    known_papers = {
        "4x6": (101.6, 152.4),
        "5x7": (127.0, 177.8),
        "a4": (210.0, 297.0),
        "letter": (215.9, 279.4),
    }
    for paper_id, dimensions in known_papers.items():
        if (
            math.isclose(float(paper_width_mm), dimensions[0], abs_tol=0.1)
            and math.isclose(float(paper_height_mm), dimensions[1], abs_tol=0.1)
        ) or (
            math.isclose(float(paper_width_mm), dimensions[1], abs_tol=0.1)
            and math.isclose(float(paper_height_mm), dimensions[0], abs_tol=0.1)
        ):
            style = "edge-to-edge" if paper_id == "4x6" else "cut-marks"
            break
    margin_mm = gap_mm = 3.0 if style == "cut-marks" else 0.0
    photo_width_mm, photo_height_mm = float(photo_width_mm), float(photo_height_mm)
    orientations = ("portrait", "landscape") if orientation == "auto" else (orientation,)
    candidates = []
    for selected_orientation in orientations:
        width, height = float(paper_width_mm), float(paper_height_mm)
        if (width > height) != (selected_orientation == "landscape"):
            width, height = height, width
        left_mm = margin_mm + page_margins.left_mm
        right_mm = margin_mm + page_margins.right_mm
        top_mm = margin_mm + page_margins.top_mm
        bottom_mm = margin_mm + page_margins.bottom_mm
        available_width = width - left_mm - right_mm
        available_height = height - top_mm - bottom_mm
        columns = max(0, math.floor((available_width + gap_mm) / (photo_width_mm + gap_mm)))
        rows = max(0, math.floor((available_height + gap_mm) / (photo_height_mm + gap_mm)))
        capacity = columns * rows
        candidates.append((
            capacity, selected_orientation, width, height, columns, rows,
            available_width, available_height,
        ))
    (
        capacity, selected_orientation, width, height, columns, rows,
        available_width, available_height,
    ) = max(
        candidates,
        key=lambda item: (item[0], item[1] == "portrait"),
    )
    if capacity < 1:
        raise AgentError("INVALID_SHEET_LAYOUT", "The selected photo does not fit on this paper.", 400)
    per_sheet = min(photos_per_sheet or capacity, capacity)
    placements = []
    for index in range(photo_count):
        page = index // per_sheet
        position = index % per_sheet
        page_count = min(per_sheet, photo_count - page * per_sheet)
        page_columns = min(columns, page_count)
        page_rows = math.ceil(page_count / page_columns)
        grid_width = page_columns * photo_width_mm + max(0, page_columns - 1) * gap_mm
        grid_height = page_rows * photo_height_mm + max(0, page_rows - 1) * gap_mm
        origin_x = left_mm + (available_width - grid_width) / 2 if fill == "centred" else left_mm
        origin_y = top_mm + (available_height - grid_height) / 2 if fill == "centred" else top_mm
        row, column = divmod(position, page_columns)
        placements.append({
            "index": index,
            "page": page,
            "row": row,
            "column": column,
            "x_mm": origin_x + column * (photo_width_mm + gap_mm),
            "y_mm": origin_y + row * (photo_height_mm + gap_mm),
            "width_mm": photo_width_mm,
            "height_mm": photo_height_mm,
        })
    return {
        "orientation": selected_orientation,
        "style": style,
        "fill": fill,
        "margin_mm": margin_mm,
        "user_margins_mm": {
            "top_mm": page_margins.top_mm,
            "right_mm": page_margins.right_mm,
            "bottom_mm": page_margins.bottom_mm,
            "left_mm": page_margins.left_mm,
        },
        "gap_mm": gap_mm,
        "capacity": capacity,
        "photos_per_sheet": per_sheet,
        "photo_count": photo_count,
        "pages": math.ceil(photo_count / per_sheet),
        "width_mm": width,
        "height_mm": height,
        "columns": columns,
        "rows": rows,
        "placements": placements,
    }


def resolve_sheet_settings(
    settings: PrintSettings,
    sheet: SheetLayout,
    photo_count: int,
) -> tuple[PrintSettings, dict]:
    photo_width_mm, photo_height_mm = get_photo_size(sheet.photo_size_id)
    orientation = (
        OrientationMode(settings.orientation_mode).value
        if settings.orientation_mode is not None
        else ("landscape" if settings.width_mm > settings.height_mm else "portrait")
    )
    layout = calculate_n_up_layout(
        paper_width_mm=settings.width_mm,
        paper_height_mm=settings.height_mm,
        paper_size_id=settings.paper_size_id,
        photo_width_mm=photo_width_mm,
        photo_height_mm=photo_height_mm,
        photo_count=photo_count,
        photos_per_sheet=sheet.photos_per_page,
        orientation=orientation,
        margins=settings.margins,
    )
    return (
        replace(
            settings,
            width_mm=layout["width_mm"],
            height_mm=layout["height_mm"],
            orientation_mode=OrientationMode(layout["orientation"]),
        ),
        layout,
    )


def resolve_orientation_settings(
    image_size: tuple[int, int],
    settings: PrintSettings,
    crop: CropRect | None = None,
) -> PrintSettings:
    try:
        width_mm = float(settings.width_mm)
        height_mm = float(settings.height_mm)
        mode = OrientationMode(settings.orientation_mode) if settings.orientation_mode is not None else None
        fit_mode = FitMode(settings.fit_mode)
    except (AttributeError, TypeError, ValueError, OverflowError) as error:
        raise AgentError("INVALID_PRINT_SETTINGS", "The print page settings are invalid.", 400) from error
    if (
        not math.isfinite(width_mm)
        or not math.isfinite(height_mm)
        or width_mm <= 0
        or height_mm <= 0
        or image_size[0] <= 0
        or image_size[1] <= 0
    ):
        raise AgentError("INVALID_PRINT_SETTINGS", "The print page settings are invalid.", 400)

    if crop is None:
        source_width, source_height = image_size
    else:
        left, top, right, bottom = validate_crop(crop, image_size)
        source_width, source_height = right - left, bottom - top

    portrait_width, portrait_height = min(width_mm, height_mm), max(width_mm, height_mm)
    if mode is None:
        selected = OrientationMode.LANDSCAPE if width_mm > height_mm else OrientationMode.PORTRAIT
    elif mode is not OrientationMode.AUTO:
        selected = mode
    elif fit_mode is FitMode.STRETCH:
        selected = OrientationMode.PORTRAIT
    else:
        margins = settings.margins
        validate_page_margins(margins, portrait_width, portrait_height)
        validate_page_margins(margins, portrait_height, portrait_width)
        source_ratio = source_width / source_height
        portrait_ratio = (
            (portrait_width - margins.left_mm - margins.right_mm)
            / (portrait_height - margins.top_mm - margins.bottom_mm)
        )
        landscape_ratio = (
            (portrait_height - margins.left_mm - margins.right_mm)
            / (portrait_width - margins.top_mm - margins.bottom_mm)
        )

        def visible_area_ratio(page_ratio: float) -> float:
            return min(source_ratio / page_ratio, page_ratio / source_ratio)

        selected = (
            OrientationMode.LANDSCAPE
            if visible_area_ratio(landscape_ratio) > visible_area_ratio(portrait_ratio)
            else OrientationMode.PORTRAIT
        )

    return replace(
        settings,
        width_mm=portrait_height if selected is OrientationMode.LANDSCAPE else portrait_width,
        height_mm=portrait_width if selected is OrientationMode.LANDSCAPE else portrait_height,
        orientation_mode=selected,
    )


def compose_print_page(
    image: Image.Image,
    settings: PrintSettings,
    dpi: tuple[int, int],
    crop: CropRect | None = None,
) -> Image.Image:
    oriented = ImageOps.exif_transpose(image)
    settings = resolve_orientation_settings(oriented.size, settings, crop)
    if crop is not None:
        bounds = validate_crop(crop, oriented.size)
        oriented = oriented.crop(bounds)
    page_width, page_height, target_width, target_height, offset_x, offset_y, ppi = _page_layout(
        oriented.size,
        settings,
        dpi,
    )
    mode = FitMode(settings.fit_mode)
    rgb = _to_rgb(oriented)

    if mode is FitMode.FILL:
        resized = ImageOps.fit(
            rgb,
            (target_width, target_height),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )
    else:
        resized = rgb.resize(
            (target_width, target_height),
            resample=Image.Resampling.LANCZOS,
        )
    page = Image.new("RGB", (page_width, page_height), "white")
    page.paste(resized, (offset_x, offset_y))
    page.info["ppi"] = ppi
    return page


class PreviewRenderer:
    def __init__(self, image_store: ImageStore) -> None:
        self._image_store = image_store

    def resolve_settings_for_image(
        self,
        image_id: str,
        settings: PrintSettings,
        crop: CropRect | None = None,
        crop_aspect_ratio: float | None = None,
    ) -> PrintSettings:
        path = self._image_store.get_local_path(image_id)
        try:
            with Image.open(path) as image:
                oriented = ImageOps.exif_transpose(image)
                effective_crop = (
                    fit_crop_to_aspect_ratio(crop, oriented.size, crop_aspect_ratio)
                    if crop_aspect_ratio is not None
                    else crop
                )
                return resolve_orientation_settings(oriented.size, settings, effective_crop)
        except AgentError:
            raise
        except (OSError, ValueError, TypeError) as error:
            raise AgentError(
                "INVALID_IMAGE",
                "The selected image is no longer available for preview.",
                400,
            ) from error

    def resolve_settings_for_sheet(
        self,
        settings: PrintSettings,
        sheet: SheetLayout,
        photo_count: int,
    ) -> PrintSettings:
        return resolve_sheet_settings(settings, sheet, photo_count)[0]

    def render(
        self,
        image_id: str,
        settings: PrintSettings,
        soft_proof: bool,
        crop: CropRect | None = None,
        crop_aspect_ratio: float | None = None,
        hard_margins_mm: PageMargins | None = None,
    ) -> PreviewResult:
        return self._render_photos(
            [PrintPhoto(image_id, crop, crop_aspect_ratio)],
            settings,
            soft_proof,
            hard_margins_mm=hard_margins_mm,
        )

    def render_sheet(
        self,
        photos: list[PrintPhoto],
        settings: PrintSettings,
        soft_proof: bool,
        layout: SheetLayout,
        hard_margins_mm: PageMargins | None = None,
    ) -> PreviewResult:
        if not photos:
            raise AgentError("INVALID_SHEET_LAYOUT", "Select at least one photo for the sheet.", 400)
        return self._render_photos(photos, settings, soft_proof, layout, hard_margins_mm)

    def _render_photos(
        self,
        photos: list[PrintPhoto],
        settings: PrintSettings,
        soft_proof: bool,
        sheet: SheetLayout | None = None,
        hard_margins_mm: PageMargins | None = None,
    ) -> PreviewResult:
        dpi = _preview_dpi(settings)
        layout = None
        if sheet is not None:
            effective_settings, layout = resolve_sheet_settings(settings, sheet, len(photos))
            validate_n_up_render_bounds(layout, dpi)
            dpi = (dpi[0], dpi[1])
        rendered_pages = []
        try:
            if layout is None:
                photo = photos[0]
                path = self._image_store.get_local_path(photo.image_id)
                with Image.open(path) as image:
                    oriented = ImageOps.exif_transpose(image)
                    effective_crop = (
                        fit_crop_to_aspect_ratio(
                            photo.crop,
                            oriented.size,
                            photo.crop_aspect_ratio,
                        )
                        if photo.crop_aspect_ratio is not None
                        else photo.crop
                    )
                    effective_settings = resolve_orientation_settings(
                        oriented.size,
                        settings,
                        effective_crop,
                    )
                    page = (
                        compose_print_page(image, effective_settings, dpi)
                        if effective_crop is None
                        else compose_print_page(image, effective_settings, dpi, effective_crop)
                    )
                page = _apply_borderless_preview_expansion(page, settings, dpi)
                rendered_pages.append(page)
            else:
                sources = []
                source_sizes = []
                for photo in photos:
                    path = self._image_store.get_local_path(photo.image_id)
                    with Image.open(path) as image:
                        source, source_size = prepare_n_up_source(
                            image,
                            photo.crop,
                            photo.crop_aspect_ratio,
                            sheet.photo_size_id,
                            dpi,
                        )
                    sources.append(source)
                    source_sizes.append(source_size)
                rendered_pages = [
                    _apply_borderless_preview_expansion(page, settings, dpi)
                    for page in compose_n_up_pages(
                        sources,
                        effective_settings,
                        dpi,
                        layout,
                        sheet,
                        source_sizes,
                    )
                ]
        except AgentError:
            raise
        except (OSError, ValueError, TypeError) as error:
            raise AgentError(
                "INVALID_IMAGE",
                "The selected image is no longer available for preview.",
                400,
            ) from error

        ppi = rendered_pages[0].info.pop("ppi")
        page_data_urls = []
        for page in rendered_pages:
            page.thumbnail((_PREVIEW_MAX_EDGE, _PREVIEW_MAX_EDGE), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            page.save(output, format="PNG")
            page_data_urls.append(
                "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")
            )

        revision_value = {
            "settings": settings.to_dict(),
            "photos": [
                {
                    **{
                        "imageId": photo.image_id,
                        "crop": photo.crop.to_dict() if photo.crop else None,
                    },
                    **(
                        {"cropAspectRatio": photo.crop_aspect_ratio}
                        if photo.crop_aspect_ratio is not None
                        else {}
                    ),
                }
                for photo in photos
            ],
            "sheet": sheet.to_dict() if sheet is not None else None,
            "softProof": soft_proof,
        }
        canonical_settings = json.dumps(
            revision_value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        warning = (
            "ICC soft proof was requested but not applied; color is managed by the printer driver."
            if soft_proof
            else "This preview is not ICC-proofed; color is managed by the printer driver."
        )
        warnings = [warning]
        if settings.borderless:
            warnings.append(
                f"Borderless preview simulates {settings.borderless_expansion_mm:g} mm "
                "of image overrun at each paper edge; edge content is cropped at the paper boundary."
            )
        if hard_margins_mm is None:
            warnings.append("Printer hard margins are unknown; content near the paper edge may be clipped.")
        elif any(
            selected < required
            for selected, required in zip(
                (
                    settings.margins.top_mm,
                    settings.margins.right_mm,
                    settings.margins.bottom_mm,
                    settings.margins.left_mm,
                ),
                (
                    hard_margins_mm.top_mm,
                    hard_margins_mm.right_mm,
                    hard_margins_mm.bottom_mm,
                    hard_margins_mm.left_mm,
                ),
            )
        ):
            warnings.append("Selected margins are smaller than the printer hard margins; edge content may be clipped.")
        return PreviewResult(
            preview_data_url=page_data_urls[0],
            ppi=ppi,
            gamut_warnings=[],
            warnings=warnings,
            settings_revision=hashlib.sha256(canonical_settings).hexdigest(),
            soft_proof_applied=False,
            preview_pages=page_data_urls,
            layout=_public_layout(layout) if layout is not None else None,
            hard_margins_mm=hard_margins_mm,
        )


def _apply_borderless_preview_expansion(
    page: Image.Image,
    settings: PrintSettings,
    dpi: tuple[int, int],
) -> Image.Image:
    if not settings.borderless:
        return page
    amount_mm = settings.borderless_expansion_mm
    try:
        valid_amount = (
            not isinstance(amount_mm, bool)
            and isinstance(amount_mm, (int, float))
            and math.isfinite(amount_mm)
            and amount_mm > 0
            and math.isfinite(settings.width_mm)
            and math.isfinite(settings.height_mm)
            and amount_mm * 2 < min(settings.width_mm, settings.height_mm)
        )
    except (TypeError, ValueError, OverflowError):
        valid_amount = False
    if not valid_amount:
        raise AgentError(
            "UNSUPPORTED_BORDERLESS_SETTING",
            "A driver-reported physical expansion is required for this preview.",
            400,
        )
    bleed_x = max(1, round(amount_mm / _MM_PER_INCH * dpi[0]))
    bleed_y = max(1, round(amount_mm / _MM_PER_INCH * dpi[1]))
    expanded_size = (page.width + 2 * bleed_x, page.height + 2 * bleed_y)
    if (
        max(expanded_size) > 2 * _PREVIEW_MAX_EDGE
        or expanded_size[0] * expanded_size[1] > 4 * _PREVIEW_MAX_EDGE**2
    ):
        raise AgentError(
            "PREVIEW_LAYOUT_TOO_LARGE",
            "The selected borderless expansion exceeds the supported preview size.",
            413,
        )
    expanded = page.resize(expanded_size, Image.Resampling.LANCZOS)
    try:
        trimmed = expanded.crop(
            (bleed_x, bleed_y, bleed_x + page.width, bleed_y + page.height)
        )
        trimmed.info.update(page.info)
    finally:
        expanded.close()
        page.close()
    return trimmed


PHOTO_SIZES = {
    "35x45": (35.0, 45.0),
    "50x70": (50.0, 70.0),
    "33x48": (33.0, 48.0),
    "51x51": (51.0, 51.0),
    "2x2": (50.8, 50.8),
}


def get_photo_size(photo_size_id: str) -> tuple[float, float]:
    try:
        return PHOTO_SIZES[photo_size_id]
    except (KeyError, TypeError):
        raise AgentError("INVALID_PHOTO_SIZE", "Choose one of the available photo sizes.", 400) from None


def prepare_n_up_source(
    image: Image.Image,
    crop: CropRect | None,
    crop_aspect_ratio: float | None,
    photo_size_id: str,
    dpi: tuple[int, int],
) -> tuple[Image.Image, tuple[int, int]]:
    source = ImageOps.exif_transpose(image)
    effective_crop = (
        fit_crop_to_aspect_ratio(crop, source.size, crop_aspect_ratio)
        if crop_aspect_ratio is not None
        else crop
    )
    if effective_crop is not None:
        source = source.crop(validate_crop(effective_crop, source.size))
    source_size = source.size
    photo_width, photo_height = get_photo_size(photo_size_id)
    target_size = (
        max(1, round(photo_width / _MM_PER_INCH * dpi[0])),
        max(1, round(photo_height / _MM_PER_INCH * dpi[1])),
    )
    source.thumbnail(target_size, Image.Resampling.LANCZOS)
    return source, source_size


def compose_n_up_pages(
    sources: list[Image.Image],
    settings: PrintSettings,
    dpi: tuple[int, int],
    layout: dict,
    sheet: SheetLayout,
    source_sizes: list[tuple[int, int]] | None = None,
) -> list[Image.Image]:
    page_width, page_height = validate_n_up_render_bounds(layout, dpi)
    photo_width, photo_height = get_photo_size(sheet.photo_size_id)
    width_px = max(1, round(photo_width / _MM_PER_INCH * dpi[0]))
    height_px = max(1, round(photo_height / _MM_PER_INCH * dpi[1]))
    ppi = min(
        min(
            source_size[0] / (photo_width / _MM_PER_INCH),
            source_size[1] / (photo_height / _MM_PER_INCH),
        )
        for source_size in (source_sizes or [source.size for source in sources])
    )
    pages = [
        Image.new("RGB", (page_width, page_height), "white")
        for _ in range(layout["pages"])
    ]
    for placement in layout["placements"]:
        source = _to_rgb(sources[placement["index"]])
        cell = ImageOps.fit(
            source,
            (width_px, height_px),
            method=Image.Resampling.LANCZOS,
        )
        x = round(placement["x_mm"] / _MM_PER_INCH * dpi[0])
        y = round(placement["y_mm"] / _MM_PER_INCH * dpi[1])
        pages[placement["page"]].paste(cell, (x, y))
    from PIL import ImageDraw

    if layout["style"] == "edge-to-edge":
        for placement in layout["placements"]:
            page = pages[placement["page"]]
            x = round(placement["x_mm"] / _MM_PER_INCH * dpi[0])
            y = round(placement["y_mm"] / _MM_PER_INCH * dpi[1])
            right = x + width_px
            bottom = y + height_px
            if any(
                other["page"] == placement["page"]
                and math.isclose(other["x_mm"], placement["x_mm"] + photo_width, abs_tol=0.01)
                and other["y_mm"] < placement["y_mm"] + photo_height
                and other["y_mm"] + photo_height > placement["y_mm"]
                for other in layout["placements"]
            ):
                ImageDraw.Draw(page).line((right, y, right, bottom), fill=(200, 200, 200), width=1)
            if any(
                other["page"] == placement["page"]
                and math.isclose(other["y_mm"], placement["y_mm"] + photo_height, abs_tol=0.01)
                and other["x_mm"] < placement["x_mm"] + photo_width
                and other["x_mm"] + photo_width > placement["x_mm"]
                for other in layout["placements"]
            ):
                ImageDraw.Draw(page).line((x, bottom, right, bottom), fill=(200, 200, 200), width=1)
    else:
        offset = max(1, round(0.3 / _MM_PER_INCH * dpi[0]))
        length = max(2, round(0.9 / _MM_PER_INCH * dpi[0]))
        for placement in layout["placements"]:
            page = pages[placement["page"]]
            x = round(placement["x_mm"] / _MM_PER_INCH * dpi[0])
            y = round(placement["y_mm"] / _MM_PER_INCH * dpi[1])
            right, bottom = x + width_px, y + height_px
            draw = ImageDraw.Draw(page)
            for corner_x, corner_y in ((x, y), (right, y), (x, bottom), (right, bottom)):
                sx = -1 if corner_x == x else 1
                sy = -1 if corner_y == y else 1
                draw.line(
                    (corner_x + sx * offset, corner_y, corner_x + sx * (offset + length), corner_y),
                    fill=(102, 102, 102),
                    width=1,
                )
                draw.line(
                    (corner_x, corner_y + sy * offset, corner_x, corner_y + sy * (offset + length)),
                    fill=(102, 102, 102),
                    width=1,
                )
    for page in pages:
        page.info["ppi"] = ppi
    return pages


def validate_n_up_render_bounds(layout: dict, dpi: tuple[int, int]) -> tuple[int, int]:
    try:
        width_px = float(layout["width_mm"]) / _MM_PER_INCH * float(dpi[0])
        height_px = float(layout["height_mm"]) / _MM_PER_INCH * float(dpi[1])
        page_count = layout["pages"]
    except (KeyError, IndexError, TypeError, ValueError, OverflowError) as error:
        raise AgentError("INVALID_PRINT_SETTINGS", "The print page settings are invalid.", 400) from error
    if (
        not math.isfinite(width_px)
        or not math.isfinite(height_px)
        or width_px <= 0
        or height_px <= 0
        or isinstance(page_count, bool)
        or not isinstance(page_count, int)
        or page_count < 1
    ):
        raise AgentError("INVALID_PRINT_SETTINGS", "The print page settings are invalid.", 400)
    if width_px > _MAX_LAYOUT_EDGE or height_px > _MAX_LAYOUT_EDGE:
        raise AgentError(
            "PRINT_LAYOUT_TOO_LARGE",
            "The selected paper layout exceeds the supported render size.",
            413,
        )
    page_width, page_height = max(1, round(width_px)), max(1, round(height_px))
    page_pixels = page_width * page_height
    if (
        max(page_width, page_height) > _MAX_LAYOUT_EDGE
        or page_pixels > _MAX_LAYOUT_PIXELS
        or page_pixels * page_count > _MAX_LAYOUT_PIXELS
    ):
        raise AgentError(
            "PRINT_LAYOUT_TOO_LARGE",
            "The selected paper layout exceeds the supported render size.",
            413,
        )
    return page_width, page_height


def validate_crop(crop: CropRect, image_size: tuple[int, int]) -> tuple[float, float, float, float]:
    values = (crop.x, crop.y, crop.width, crop.height)
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        for value in values
    ):
        raise AgentError("INVALID_CROP", "The crop rectangle is invalid.", 400)
    x, y, width, height = (float(value) for value in values)
    if (
        x < 0
        or y < 0
        or width <= 0
        or height <= 0
        or x + width > image_size[0]
        or y + height > image_size[1]
    ):
        raise AgentError("INVALID_CROP", "The crop rectangle must stay inside the oriented photo.", 400)
    return x, y, x + width, y + height


def fit_crop_to_aspect_ratio(
    crop: CropRect | None,
    image_size: tuple[int, int],
    aspect_ratio: float,
) -> CropRect:
    if (
        isinstance(aspect_ratio, bool)
        or not isinstance(aspect_ratio, (int, float))
        or not math.isfinite(aspect_ratio)
        or aspect_ratio <= 0
    ):
        raise AgentError("INVALID_CROP", "The crop aspect ratio must be a positive number.", 400)
    if crop is None:
        left, top, right, bottom = 0.0, 0.0, float(image_size[0]), float(image_size[1])
    else:
        left, top, right, bottom = validate_crop(crop, image_size)
    width, height = right - left, bottom - top
    ratio = float(aspect_ratio)
    if width / height > ratio:
        width = height * ratio
    else:
        height = width / ratio
    if not math.isfinite(width) or not math.isfinite(height) or width <= 0 or height <= 0:
        raise AgentError("INVALID_CROP", "The crop aspect ratio is outside the supported range.", 400)
    return CropRect(
        left + (right - left - width) / 2,
        top + (bottom - top - height) / 2,
        width,
        height,
    )


def _page_layout(
    image_size: tuple[int, int],
    settings: PrintSettings,
    dpi: tuple[int, int],
) -> tuple[int, int, int, int, int, int, float]:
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
    margins = settings.margins
    validate_page_margins(margins, paper_width_mm, paper_height_mm)
    left_px = round(margins.left_mm / _MM_PER_INCH * dpi_x)
    right_px = round(margins.right_mm / _MM_PER_INCH * dpi_x)
    top_px = round(margins.top_mm / _MM_PER_INCH * dpi_y)
    bottom_px = round(margins.bottom_mm / _MM_PER_INCH * dpi_y)
    content_width = page_width - left_px - right_px
    content_height = page_height - top_px - bottom_px
    if content_width <= 0 or content_height <= 0:
        raise AgentError("INVALID_PRINT_SETTINGS", "The print margins leave no printable area.", 400)
    if (
        max(page_width, page_height) > _MAX_LAYOUT_EDGE
        or page_width * page_height > _MAX_LAYOUT_PIXELS
    ):
        raise AgentError(
            "PRINT_LAYOUT_TOO_LARGE",
            "The selected paper layout exceeds the supported render size.",
            413,
        )
    width_ppi = image_size[0] / ((paper_width_mm - margins.left_mm - margins.right_mm) / _MM_PER_INCH)
    height_ppi = image_size[1] / ((paper_height_mm - margins.top_mm - margins.bottom_mm) / _MM_PER_INCH)
    if not math.isfinite(width_ppi) or not math.isfinite(height_ppi):
        raise AgentError("INVALID_PRINT_SETTINGS", "The print page settings are invalid.", 400)

    if fit_mode is FitMode.FIT:
        ppi = max(width_ppi, height_ppi)
        target_width = max(1, min(content_width, round(image_size[0] / ppi * dpi_x)))
        target_height = max(1, min(content_height, round(image_size[1] / ppi * dpi_y)))
        offset_x = left_px + (content_width - target_width) // 2
        offset_y = top_px + (content_height - target_height) // 2
    elif fit_mode is FitMode.FILL:
        ppi = min(width_ppi, height_ppi)
        target_width, target_height = content_width, content_height
        offset_x, offset_y = left_px, top_px
    else:
        ppi = min(width_ppi, height_ppi)
        target_width, target_height = content_width, content_height
        offset_x, offset_y = left_px, top_px
    return page_width, page_height, target_width, target_height, offset_x, offset_y, ppi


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


def _public_layout(layout: dict) -> dict:
    return {
        "orientation": layout["orientation"],
        "style": layout["style"],
        "fill": layout["fill"],
        "capacity": layout["capacity"],
        "photosPerPage": layout["photos_per_sheet"],
        "photoCount": layout["photo_count"],
        "pageCount": layout["pages"],
        "widthMm": layout["width_mm"],
        "heightMm": layout["height_mm"],
        "marginMm": layout["margin_mm"],
        "gapMm": layout["gap_mm"],
        "userMarginsMm": {
            "topMm": layout["user_margins_mm"]["top_mm"],
            "rightMm": layout["user_margins_mm"]["right_mm"],
            "bottomMm": layout["user_margins_mm"]["bottom_mm"],
            "leftMm": layout["user_margins_mm"]["left_mm"],
        },
        "placements": [
            {
                "index": item["index"],
                "page": item["page"],
                "row": item["row"],
                "column": item["column"],
                "xMm": item["x_mm"],
                "yMm": item["y_mm"],
                "widthMm": item["width_mm"],
                "heightMm": item["height_mm"],
            }
            for item in layout["placements"]
        ],
    }
