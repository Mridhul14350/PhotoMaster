import base64
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from photomaster_print.errors import AgentError
from photomaster_print.images import ImageStore
from photomaster_print.imaging.preview import PreviewRenderer, compose_print_page
from photomaster_print.models import (
    ColorOwner,
    CropRect,
    FitMode,
    PrintSettings,
    RenderingIntent,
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

    def test_settings_revision_is_sha256_of_canonical_settings_json(self):
        settings = _settings()
        canonical = json.dumps(
            settings.to_dict(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")

        result = self.renderer.render(self.image_id, settings, False)

        self.assertEqual(result.settings_revision, hashlib.sha256(canonical).hexdigest())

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


if __name__ == "__main__":
    unittest.main()
