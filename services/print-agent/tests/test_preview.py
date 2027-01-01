import base64
import hashlib
import io
import json
import tempfile
import unittest
from dataclasses import replace
from unittest import mock
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import photomaster_print.imaging.preview as preview_module
from photomaster_print.errors import AgentError
from photomaster_print.images import ImageStore
from photomaster_print.imaging.preview import PreviewRenderer, compose_print_page
from photomaster_print.models import (
    ColorOwner,
    CropRect,
    FitMode,
    OrientationMode,
    PageMargins,
    PrintSettings,
    PrintPhoto,
    RenderingIntent,
    SheetLayout,
)


def _settings(width_mm=100, height_mm=150, fit_mode=FitMode.FIT):
    return PrintSettings(
        "Local printer",
        "custom-paper",
        width_mm,
        height_mm,
        fit_mode,
        "photo",
        "high",
        False,
        None,
        RenderingIntent.PERCEPTUAL,
        ColorOwner.DRIVER,
    )


class PrintPageCompositionTests(unittest.TestCase):
    def test_aspect_ratio_crop_remains_inside_source(self):
        source = Image.new("RGB", (400, 300), "blue")
        starting_crop = CropRect(100, 50, 300, 200)
        ratios = (1, 3 / 2, 4 / 3, 5 / 7, 16 / 9)

        for ratio in ratios:
            with self.subTest(ratio=ratio):
                crop = preview_module.fit_crop_to_aspect_ratio(
                    starting_crop,
                    source.size,
                    ratio,
                )
                self.assertGreaterEqual(crop.x, starting_crop.x)
                self.assertGreaterEqual(crop.y, starting_crop.y)
                self.assertLessEqual(crop.x + crop.width, starting_crop.x + starting_crop.width)
                self.assertLessEqual(crop.y + crop.height, starting_crop.y + starting_crop.height)
                self.assertAlmostEqual(crop.width / crop.height, ratio)

        square_crop = preview_module.fit_crop_to_aspect_ratio(
            starting_crop,
            source.size,
            1,
        )
        page = compose_print_page(
            source,
            _settings(),
            (25.4, 25.4),
            square_crop,
        )
        self.assertLess(page.info["ppi"], 240)

        with self.assertRaises(AgentError) as raised:
            preview_module.fit_crop_to_aspect_ratio(starting_crop, source.size, 0)
        self.assertEqual(raised.exception.code, "INVALID_CROP")

    def test_auto_orientation_uses_best_fit_and_manual_modes_override_it(self):
        automatic = replace(_settings(), orientation_mode=OrientationMode.AUTO)

        landscape = compose_print_page(Image.new("RGB", (300, 100)), automatic, (25.4, 25.4))
        portrait = compose_print_page(Image.new("RGB", (100, 300)), automatic, (25.4, 25.4))
        tied = compose_print_page(Image.new("RGB", (100, 100)), automatic, (25.4, 25.4))
        manual = compose_print_page(
            Image.new("RGB", (300, 100)),
            replace(automatic, orientation_mode=OrientationMode.PORTRAIT),
            (25.4, 25.4),
        )

        self.assertEqual(landscape.size, (150, 100))
        self.assertEqual(portrait.size, (100, 150))
        self.assertEqual(tied.size, (100, 150))
        self.assertEqual(manual.size, (100, 150))

    def test_auto_orientation_rejects_margins_that_leave_no_candidate_printable_area(self):
        settings = replace(
            _settings(),
            orientation_mode=OrientationMode.AUTO,
            margins=PageMargins(top_mm=110),
        )

        with self.assertRaises(AgentError) as raised:
            compose_print_page(Image.new("RGB", (100, 100)), settings, (25.4, 25.4))

        self.assertEqual(raised.exception.code, "INVALID_PRINT_SETTINGS")

    def test_margins_inset_the_content_area_and_keep_the_image_centered(self):
        settings = replace(
            _settings(100, 100),
            margins=PageMargins(top_mm=5, right_mm=20, bottom_mm=15, left_mm=10),
        )

        page = compose_print_page(Image.new("RGB", (100, 100), "red"), settings, (25.4, 25.4))

        self.assertEqual(page.size, (100, 100))
        self.assertEqual(page.getpixel((9, 50)), (255, 255, 255))
        self.assertEqual(page.getpixel((10, 10)), (255, 0, 0))
        self.assertEqual(page.getpixel((79, 79)), (255, 0, 0))
        self.assertEqual(page.getpixel((80, 50)), (255, 255, 255))

    def test_margins_must_be_nonnegative_and_leave_printable_area(self):
        source = Image.new("RGB", (2, 2), "red")
        for margins in (
            PageMargins(top_mm=-1),
            PageMargins(left_mm=100, right_mm=0),
        ):
            with self.subTest(margins=margins), self.assertRaises(AgentError) as raised:
                compose_print_page(source, replace(_settings(100, 100), margins=margins), (25, 25))
            self.assertEqual(raised.exception.code, "INVALID_PRINT_SETTINGS")

    def test_rejects_oversized_print_layout_before_allocating(self):
        source = Image.new("RGB", (4, 4))
        oversized = _settings(1000, 1000)
        allocation_error = AgentError("ALLOCATION_ATTEMPTED", "allocation reached", 500)

        with patch.object(Image.Image, "resize", side_effect=allocation_error):
            with self.assertRaises(AgentError) as raised:
                compose_print_page(source, oversized, (300, 300))

        self.assertEqual(raised.exception.code, "PRINT_LAYOUT_TOO_LARGE")

    def test_extreme_finite_paper_dimensions_return_structured_error(self):
        source = Image.new("RGB", (4, 4))

        with self.assertRaises((AgentError, OverflowError)) as raised:
            compose_print_page(source, _settings(1e308, 100), (300, 300))

        self.assertIsInstance(raised.exception, AgentError)
        self.assertEqual(raised.exception.code, "PRINT_LAYOUT_TOO_LARGE")

    def test_composition_uses_exif_oriented_dimensions_for_placement_and_ppi(self):
        source = Image.new("RGB", (40, 20), "red")
        exif = Image.Exif()
        exif[274] = 6
        source.info["exif"] = exif.tobytes()

        page = compose_print_page(source, _settings(), (254, 254))

        self.assertEqual(page.size, (1000, 1500))
        self.assertEqual(page.getpixel((50, 750)), (255, 255, 255))
        self.assertEqual(page.getpixel((500, 750)), (255, 0, 0))
        self.assertAlmostEqual(page.info["ppi"], 40 / (150 / 25.4))

    def test_crop_is_applied_in_oriented_source_coordinates(self):
        source = Image.new("RGB", (4, 2), "red")
        for x in range(2, 4):
            for y in range(2):
                source.putpixel((x, y), (0, 0, 255))
        exif = Image.Exif()
        exif[274] = 6
        source.info["exif"] = exif.tobytes()

        page = compose_print_page(
            source,
            _settings(),
            (254, 254),
            crop=CropRect(0, 2, 2, 2),
        )

        self.assertEqual(page.size, (1000, 1500))
        self.assertEqual(page.getpixel((500, 750)), (0, 0, 255))

    def test_crop_bounds_are_checked_against_oriented_dimensions(self):
        source = Image.new("RGB", (4, 2), "red")
        exif = Image.Exif()
        exif[274] = 6
        source.info["exif"] = exif.tobytes()

        with self.assertRaises(AgentError) as raised:
            compose_print_page(
                source,
                _settings(),
                (254, 254),
                CropRect(0, 3, 2, 2),
            )

        self.assertEqual(raised.exception.code, "INVALID_CROP")

    def test_fit_preserves_aspect_and_centres_image_on_exact_physical_page(self):
        source = Image.new("RGB", (40, 20), "red")

        page = compose_print_page(source, _settings(), (254, 254))

        self.assertEqual(page.size, (1000, 1500))
        self.assertEqual(page.getpixel((500, 700)), (255, 0, 0))
        self.assertEqual(page.getpixel((500, 300)), (255, 255, 255))
        self.assertEqual(page.getpixel((500, 1200)), (255, 255, 255))

    def test_fill_crops_to_cover_page_and_reports_effective_ppi(self):
        source = Image.new("RGB", (4, 2), "red")
        for x in range(2, 4):
            for y in range(2):
                source.putpixel((x, y), (0, 0, 255))

        page = compose_print_page(source, _settings(2 * 25.4, 3 * 25.4, FitMode.FILL), (25, 25))

        self.assertEqual(page.size, (50, 75))
        self.assertEqual(page.getpixel((1, 37)), (255, 0, 0))
        self.assertEqual(page.getpixel((48, 37)), (0, 0, 255))

    def test_stretch_fills_page_without_preserving_source_aspect(self):
        source = Image.new("RGB", (4, 2), "red")

        page = compose_print_page(
            source,
            _settings(2 * 25.4, 3 * 25.4, FitMode.STRETCH),
            (25, 25),
        )

        self.assertEqual(page.size, (50, 75))
        self.assertEqual(page.getpixel((0, 0)), (255, 0, 0))

    def test_rotated_paper_dimensions_are_used_as_supplied(self):
        page = compose_print_page(
            Image.new("RGB", (2, 3)),
            _settings(150, 100),
            (254, 254),
        )

        self.assertEqual(page.size, (1500, 1000))

    def test_ppi_uses_fit_fill_and_stretch_placement(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.png"
            Image.new("RGB", (4, 2)).save(path)
            store = ImageStore()
            image_id = store.open_image(path).id
            renderer = PreviewRenderer(store)

            fit_ppi = renderer.render(
                image_id,
                _settings(2 * 25.4, 3 * 25.4, FitMode.FIT),
                False,
            ).ppi
            fill_ppi = renderer.render(
                image_id,
                _settings(2 * 25.4, 3 * 25.4, FitMode.FILL),
                False,
            ).ppi
            stretch_ppi = renderer.render(
                image_id,
                _settings(2 * 25.4, 3 * 25.4, FitMode.STRETCH),
                False,
            ).ppi

        self.assertAlmostEqual(fit_ppi, 2.0)
        self.assertAlmostEqual(fill_ppi, 2 / 3)
        self.assertAlmostEqual(stretch_ppi, 2 / 3)


class PreviewRendererTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.source = self.root / "source.png"
        Image.new("RGB", (300, 400), "blue").save(self.source)
        self.source_bytes = self.source.read_bytes()
        self.store = ImageStore()
        self.image_id = self.store.open_image(self.source).id
        self.renderer = PreviewRenderer(self.store)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_preview_is_full_sheet_and_bounded_to_1600_pixels(self):
        settings = _settings(150, 200)

        result = self.renderer.render(self.image_id, settings, False)

        self.assertTrue(result.preview_data_url.startswith("data:image/png;base64,"))
        preview_bytes = base64.b64decode(result.preview_data_url.split(",", 1)[1])
        with Image.open(io.BytesIO(preview_bytes)) as preview:
            self.assertLessEqual(max(preview.size), 1600)
            self.assertAlmostEqual(preview.width / preview.height, 150 / 200, places=2)
            self.assertEqual(preview.getpixel((0, 0)), (0, 0, 255))
        self.assertEqual(result.ppi, 50.8)
        self.assertEqual(self.source.read_bytes(), self.source_bytes)

    def test_n_up_preview_downsizes_sources_to_the_print_cell_without_losing_source_ppi(self):
        large_source = self.root / "large-source.png"
        Image.new("RGB", (4000, 3000), "blue").save(large_source)
        image_id = self.store.open_image(large_source).id
        original_compose = preview_module.compose_n_up_pages
        captured_sizes = []

        def capture_sources(sources, *args, **kwargs):
            captured_sizes.extend(source.size for source in sources)
            return original_compose(sources, *args, **kwargs)

        with patch.object(preview_module, "compose_n_up_pages", side_effect=capture_sources):
            result = self.renderer.render_sheet(
                [PrintPhoto(image_id, None)],
                _settings(),
                False,
                SheetLayout("35x45", 1),
            )

        self.assertTrue(captured_sizes)
        self.assertLessEqual(captured_sizes[0][0], round(35 / 25.4 * 300))
        self.assertLessEqual(captured_sizes[0][1], round(45 / 25.4 * 300))
        self.assertGreater(result.ppi, 1000)

    def test_preview_surfaces_hard_margins_and_warns_when_they_are_unknown_or_exceeded(self):
        settings = _settings()

        unknown = self.renderer.render(self.image_id, settings, False)
        known = PageMargins(top_mm=2, right_mm=2, bottom_mm=2, left_mm=2)
        measured = self.renderer.render(
            self.image_id,
            settings,
            False,
            hard_margins_mm=known,
        )

        self.assertIsNone(unknown.hard_margins_mm)
        self.assertTrue(any("hard margins are unknown" in warning for warning in unknown.warnings))
        self.assertEqual(measured.hard_margins_mm, known)
        self.assertTrue(any("smaller than the printer hard margins" in warning for warning in measured.warnings))

    def test_borderless_preview_shows_reported_overrun_and_edge_crop(self):
        source = Image.new("RGB", (20, 20), "red")
        for coordinate in range(20):
            source.putpixel((coordinate, 0), (0, 0, 255))
            source.putpixel((coordinate, 19), (0, 0, 255))
            source.putpixel((0, coordinate), (0, 0, 255))
            source.putpixel((19, coordinate), (0, 0, 255))
        source_path = self.root / "borderless-source.png"
        source.save(source_path)
        image_id = self.store.open_image(source_path).id
        settings = replace(
            _settings(100, 100, FitMode.STRETCH),
            borderless=True,
            borderless_expansion_id="driver-reported",
            borderless_expansion_mm=15.0,
        )

        result = self.renderer.render(image_id, settings, False)

        preview_bytes = base64.b64decode(result.preview_data_url.split(",", 1)[1])
        with Image.open(io.BytesIO(preview_bytes)) as preview:
            self.assertEqual(preview.getpixel((0, 0)), (255, 0, 0))
            self.assertEqual(preview.getpixel((preview.width // 2, preview.height // 2)), (255, 0, 0))
        self.assertTrue(any("15 mm" in warning and "cropped" in warning for warning in result.warnings))

    def test_preview_composes_large_paper_at_bounded_resolution(self):
        settings = _settings(1000, 1000)
        composed_at = []

        def capture_composition(image, selected_settings, dpi):
            composed_at.append(dpi)
            width = round(selected_settings.width_mm / 25.4 * dpi[0])
            height = round(selected_settings.height_mm / 25.4 * dpi[1])
            self.assertLessEqual(max(width, height), 1600)
            return compose_print_page(image, selected_settings, dpi)

        with patch(
            "photomaster_print.imaging.preview.compose_print_page",
            side_effect=capture_composition,
        ):
            result = self.renderer.render(self.image_id, settings, False)

        self.assertEqual(len(composed_at), 1)
        preview_bytes = base64.b64decode(result.preview_data_url.split(",", 1)[1])
        with Image.open(io.BytesIO(preview_bytes)) as preview:
            self.assertLessEqual(max(preview.size), 1600)

    def test_rejects_extreme_preview_layout_before_composition(self):
        settings = _settings(1_000_000, 1_000_000)
        composition_error = AgentError("COMPOSITION_ATTEMPTED", "composition reached", 500)

        with patch(
            "photomaster_print.imaging.preview.compose_print_page",
            side_effect=composition_error,
        ):
            with self.assertRaises(AgentError) as raised:
                self.renderer.render(self.image_id, settings, False)

        self.assertEqual(raised.exception.code, "PREVIEW_LAYOUT_TOO_LARGE")

    def test_soft_proof_is_explicitly_false_with_a_color_warning(self):
        result = self.renderer.render(self.image_id, _settings(), True)

        self.assertFalse(result.soft_proof_applied)
        self.assertTrue(any("ICC" in warning and "driver" in warning for warning in result.warnings))
        self.assertEqual(result.gamut_warnings, [])

    def test_preview_revision_covers_effective_settings(self):
        settings = _settings()
        result = self.renderer.render(self.image_id, settings, False)
        revision_value = {
            "settings": settings.to_dict(),
            "photos": [{"imageId": self.image_id, "crop": None}],
            "sheet": None,
            "softProof": False,
        }
        canonical = json.dumps(
            revision_value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")

        self.assertEqual(result.settings_revision, hashlib.sha256(canonical).hexdigest())

        other_source = self.root / "other.png"
        Image.new("RGB", (300, 400), "red").save(other_source)
        other_image_id = self.store.open_image(other_source).id
        revisions = (
            self.renderer.render(other_image_id, settings, False).settings_revision,
            self.renderer.render(
                self.image_id, replace(settings, fit_mode=FitMode.FILL), False
            ).settings_revision,
            self.renderer.render(
                self.image_id, settings, False, CropRect(10, 20, 200, 250)
            ).settings_revision,
            self.renderer.render(self.image_id, settings, True).settings_revision,
        )
        self.assertTrue(all(revision != result.settings_revision for revision in revisions))

    def test_preview_revision_includes_the_selected_crop_aspect_ratio(self):
        settings = _settings()
        original = self.renderer.render(self.image_id, settings, False)
        ratio_locked = self.renderer.render(
            self.image_id,
            settings,
            False,
            crop_aspect_ratio=1,
        )

        self.assertNotEqual(original.settings_revision, ratio_locked.settings_revision)

    def test_preview_serialization_does_not_expose_source_path_or_source_bytes(self):
        result = self.renderer.render(self.image_id, _settings(), False)
        serialized = json.dumps(result.to_dict())

        self.assertNotIn(str(self.root), serialized)
        self.assertNotIn(base64.b64encode(self.source_bytes).decode("ascii"), serialized)

    def test_unknown_image_id_is_not_disclosed_or_rendered(self):
        with self.assertRaises(AgentError) as raised:
            self.renderer.render("../source.png", _settings(), False)

        self.assertEqual(raised.exception.code, "IMAGE_NOT_FOUND")
        self.assertNotIn(str(self.source), raised.exception.message)


class NUpLayoutTests(unittest.TestCase):
    def test_user_margins_are_additional_to_existing_cut_mark_spacing(self):
        from photomaster_print.imaging.preview import calculate_n_up_layout

        layout = calculate_n_up_layout(
            paper_width_mm=127,
            paper_height_mm=177.8,
            paper_size_id="5x7",
            photo_width_mm=35,
            photo_height_mm=45,
            photo_count=1,
            fill="corner",
            margins=PageMargins(top_mm=5, right_mm=7, bottom_mm=9, left_mm=11),
        )

        self.assertEqual(layout["margin_mm"], 3)
        self.assertEqual(layout["user_margins_mm"], {
            "top_mm": 5,
            "right_mm": 7,
            "bottom_mm": 9,
            "left_mm": 11,
        })
        self.assertEqual(layout["placements"][0]["x_mm"], 14)
        self.assertEqual(layout["placements"][0]["y_mm"], 8)

    def test_n_up_uses_existing_sheet_defaults_and_order(self):
        from photomaster_print.imaging.preview import calculate_n_up_layout

        expected = calculate_n_up_layout(
            paper_width_mm=101.6,
            paper_height_mm=152.4,
            paper_size_id='4x6',
            photo_width_mm=35,
            photo_height_mm=45,
            photo_count=5,
        )
        self.assertEqual(expected['orientation'], 'landscape')
        self.assertEqual(expected['style'], 'edge-to-edge')
        self.assertEqual(expected['fill'], 'centred')
        self.assertEqual(expected['capacity'], 8)
        self.assertEqual(expected['photo_count'], 5)
        self.assertEqual([item['index'] for item in expected['placements']], [0, 1, 2, 3, 4])
        self.assertEqual(expected['pages'], 1)
        self.assertAlmostEqual(expected['placements'][0]["x_mm"], 6.2)

        overflow = calculate_n_up_layout(
            paper_width_mm=101.6,
            paper_height_mm=152.4,
            paper_size_id="4x6",
            photo_width_mm=35,
            photo_height_mm=45,
            photo_count=10,
            photos_per_sheet=99,
        )
        self.assertEqual(overflow["photos_per_sheet"], 8)
        self.assertEqual(overflow["pages"], 2)
        self.assertEqual([item["index"] for item in overflow["placements"]], list(range(10)))
        self.assertEqual([item["page"] for item in overflow["placements"]], [0] * 8 + [1] * 2)
        four_per_page = calculate_n_up_layout(
            paper_width_mm=101.6,
            paper_height_mm=152.4,
            paper_size_id="4x6",
            photo_width_mm=35,
            photo_height_mm=45,
            photo_count=5,
            photos_per_sheet=4,
        )
        self.assertEqual(four_per_page["pages"], 2)
        self.assertEqual([item["page"] for item in four_per_page["placements"]], [0, 0, 0, 0, 1])

        cut_marks = calculate_n_up_layout(
            paper_width_mm=127,
            paper_height_mm=177.8,
            paper_size_id='5x7',
            photo_width_mm=35,
            photo_height_mm=45,
            photo_count=1,
        )
        self.assertEqual(cut_marks['orientation'], 'portrait')
        self.assertEqual(cut_marks['style'], 'cut-marks')
        self.assertEqual(cut_marks['margin_mm'], 3)
        self.assertEqual(cut_marks['gap_mm'], 3)

    def test_n_up_composition_places_each_ordered_crop_and_creates_overflow_page(self):
        from photomaster_print.imaging.preview import calculate_n_up_layout, compose_n_up_pages
        from photomaster_print.models import SheetLayout

        layout = calculate_n_up_layout(
            paper_width_mm=127,
            paper_height_mm=177.8,
            paper_size_id="5x7",
            photo_width_mm=50,
            photo_height_mm=70,
            photo_count=5,
            photos_per_sheet=2,
        )
        sources = [Image.new("RGB", (10, 10), (index * 40, 0, 0)) for index in range(5)]
        pages = compose_n_up_pages(
            sources,
            _settings(127, 177.8),
            (25, 25),
            layout,
            SheetLayout("50x70", 2),
        )
        self.assertEqual(len(pages), 3)
        first, second = layout["placements"][0], layout["placements"][1]
        first_pixel = (round(first["x_mm"] / 25.4 * 25) + 2, round(first["y_mm"] / 25.4 * 25) + 2)
        second_pixel = (round(second["x_mm"] / 25.4 * 25) + 2, round(second["y_mm"] / 25.4 * 25) + 2)
        self.assertEqual(pages[0].getpixel(first_pixel), (0, 0, 0))
        self.assertEqual(pages[0].getpixel(second_pixel), (40, 0, 0))
        last = layout["placements"][4]
        last_pixel = (round(last["x_mm"] / 25.4 * 25) + 2, round(last["y_mm"] / 25.4 * 25) + 2)
        self.assertEqual(pages[2].getpixel(last_pixel), (160, 0, 0))

    def test_sheet_preview_renders_all_pages_with_each_crop_in_selection_order(self):
        from photomaster_print.models import PrintPhoto, SheetLayout

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = ImageStore()
            renderer = PreviewRenderer(store)
            ids = []
            for index, color in enumerate(("red", "green", "blue")):
                path = root / f"{index}.png"
                Image.new("RGB", (30, 40), color).save(path)
                ids.append(store.open_image(path).id)
            result = renderer.render_sheet(
                [PrintPhoto(image_id) for image_id in ids],
                _settings(101.6, 152.4),
                False,
                SheetLayout("50x70", 2),
            )

        self.assertEqual(len(result.preview_pages), 2)
        self.assertEqual(result.layout["pageCount"], 2)
        self.assertTrue(all(page.startswith("data:image/png;base64,") for page in result.preview_pages))

    def test_n_up_preview_honors_explicit_paper_orientation(self):
        from photomaster_print.models import PrintPhoto, SheetLayout

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "photo.png"
            Image.new("RGB", (30, 40), "blue").save(path)
            store = ImageStore()
            photo = PrintPhoto(store.open_image(path).id)
            result = PreviewRenderer(store).render_sheet(
                [photo],
                _settings(101.6, 152.4),
                False,
                SheetLayout("35x45", 1),
            )

        self.assertEqual(result.layout["orientation"], "portrait")
        self.assertEqual((result.layout["widthMm"], result.layout["heightMm"]), (101.6, 152.4))

    def test_n_up_render_rejects_oversized_page_and_total_batch_before_allocation(self):
        from photomaster_print.errors import AgentError
        from photomaster_print.imaging.preview import calculate_n_up_layout, compose_n_up_pages
        from photomaster_print.models import SheetLayout

        sources = [Image.new("RGB", (1, 1), "blue") for _ in range(100)]
        layout = calculate_n_up_layout(
            paper_width_mm=101.6,
            paper_height_mm=152.4,
            paper_size_id="4x6",
            photo_width_mm=35,
            photo_height_mm=45,
            photo_count=100,
            photos_per_sheet=1,
            orientation="portrait",
        )
        original_new = Image.new
        with mock.patch.object(
            Image,
            "new",
            side_effect=lambda *args, **kwargs: original_new("RGB", (1, 1), "white"),
        ) as allocate:
            with self.assertRaises(AgentError) as batch_error:
                compose_n_up_pages(
                    sources,
                    _settings(101.6, 152.4),
                    (300, 300),
                    layout,
                    SheetLayout("35x45", 1),
                )
            allocate.assert_not_called()
        self.assertEqual(batch_error.exception.code, "PRINT_LAYOUT_TOO_LARGE")

        single_page_layout = calculate_n_up_layout(
            paper_width_mm=101.6,
            paper_height_mm=152.4,
            paper_size_id="4x6",
            photo_width_mm=35,
            photo_height_mm=45,
            photo_count=1,
            photos_per_sheet=1,
            orientation="portrait",
        )
        with mock.patch.object(
            Image,
            "new",
            side_effect=lambda *args, **kwargs: original_new("RGB", (1, 1), "white"),
        ) as allocate:
            with self.assertRaises(AgentError) as page_error:
                compose_n_up_pages(
                    sources[:1],
                    _settings(101.6, 152.4),
                    (5000, 5000),
                    single_page_layout,
                    SheetLayout("35x45", 1),
                )
            allocate.assert_not_called()
        self.assertEqual(page_error.exception.code, "PRINT_LAYOUT_TOO_LARGE")
        for source in sources:
            source.close()


if __name__ == "__main__":
    unittest.main()
