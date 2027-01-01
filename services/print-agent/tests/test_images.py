import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageCms

from photomaster_print.errors import AgentError
from photomaster_print.images import ImageStore


class ImageStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.store = ImageStore()

    def tearDown(self):
        self.store.close()
        self.temp_dir.cleanup()

    def _save_image(self, name, image, format_name, **options):
        path = self.root / name
        image.save(path, format=format_name, **options)
        return path

    def test_reads_jpeg_metadata_and_keeps_source_file_unchanged(self):
        path = self._save_image("portrait.jpg", Image.new("RGB", (37, 23)), "JPEG")
        source_bytes = path.read_bytes()

        metadata = self.store.open_image(path)

        self.assertEqual((metadata.width_px, metadata.height_px), (37, 23))
        self.assertEqual(metadata.color_mode, "RGB")
        self.assertEqual(metadata.bit_depth, 8)
        self.assertEqual(metadata.file_name, "portrait.jpg")
        self.assertEqual(path.read_bytes(), source_bytes)

    def test_reads_png_metadata_and_embedded_profile_without_conversion(self):
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        path = self._save_image(
            "profile.png",
            Image.new("RGB", (11, 7), (12, 34, 56)),
            "PNG",
            icc_profile=profile,
        )
        source_bytes = path.read_bytes()

        metadata = self.store.open_image(path)

        self.assertEqual((metadata.width_px, metadata.height_px), (11, 7))
        self.assertEqual(metadata.color_mode, "RGB")
        self.assertEqual(metadata.bit_depth, 8)
        self.assertTrue(metadata.embedded_profile_name)
        self.assertEqual(path.read_bytes(), source_bytes)

    def test_browser_upload_is_saved_under_a_safe_name_and_removed_when_expired(self):
        now = [10.0]
        store = ImageStore(ttl_seconds=5, clock=lambda: now[0])
        self.addCleanup(store.close)
        content = io.BytesIO()
        Image.new("RGB", (4, 3), "red").save(content, format="PNG")

        metadata = store.open_uploaded_image(r"..\private\portrait.png", content.getvalue())

        stored_path = store.get_local_path(metadata.id)
        self.assertEqual(metadata.file_name, "portrait.png")
        self.assertTrue(stored_path.is_file())
        self.assertNotEqual(stored_path.parent, self.root)
        now[0] = 15.0
        with self.assertRaises(AgentError) as raised:
            store.get_metadata(metadata.id)
        self.assertEqual(raised.exception.code, "IMAGE_EXPIRED")
        self.assertFalse(stored_path.exists())

    def test_path_like_embedded_profile_description_is_not_serialized(self):
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        path = self._save_image(
            "profile.png",
            Image.new("RGB", (11, 7)),
            "PNG",
            icc_profile=profile,
        )
        private_description = r"C:\Users\Alice\Local Photos\secret.icc"

        with patch(
            "photomaster_print.images.ImageCms.getProfileDescription",
            return_value=private_description,
        ):
            metadata = self.store.open_image(path)

        serialized = json.dumps(metadata.to_dict())
        self.assertNotIn(private_description, serialized)
        self.assertEqual(metadata.embedded_profile_name, "Embedded ICC profile")

    def test_reads_tiff_16_bit_metadata(self):
        path = self._save_image("sixteen.tiff", Image.new("I;16", (9, 5), 1024), "TIFF")

        metadata = self.store.open_image(path)

        self.assertEqual((metadata.width_px, metadata.height_px), (9, 5))
        self.assertEqual(metadata.bit_depth, 16)

    def test_reads_png_16_bit_metadata(self):
        path = self._save_image("sixteen.png", Image.new("I;16", (9, 5), 1024), "PNG")

        metadata = self.store.open_image(path)

        self.assertEqual((metadata.width_px, metadata.height_px), (9, 5))
        self.assertEqual(metadata.bit_depth, 16)

    def test_reads_16_bit_per_channel_png_metadata(self):
        path = self.root / "rgb-sixteen.png"
        path.write_bytes(_rgb16_png(2, 1))

        metadata = self.store.open_image(path)

        self.assertEqual((metadata.width_px, metadata.height_px), (2, 1))
        self.assertEqual(metadata.bit_depth, 16)

    def test_reads_tiff_8_bit_metadata(self):
        path = self._save_image("eight.tiff", Image.new("RGB", (9, 5)), "TIFF")

        metadata = self.store.open_image(path)

        self.assertEqual(metadata.color_mode, "RGB")
        self.assertEqual(metadata.bit_depth, 8)

    def test_applies_exif_orientation_to_metadata_dimensions(self):
        image = Image.new("RGB", (3, 2))
        exif = Image.Exif()
        exif[274] = 6
        path = self._save_image("rotated.jpg", image, "JPEG", exif=exif)

        metadata = self.store.open_image(path)

        self.assertEqual((metadata.width_px, metadata.height_px), (2, 3))

    def test_reports_missing_profile_without_changing_or_reencoding_source(self):
        path = self._save_image("unprofiled.png", Image.new("RGB", (4, 3)), "PNG")
        source_bytes = path.read_bytes()

        metadata = self.store.open_image(path)

        self.assertIsNone(metadata.embedded_profile_name)
        self.assertEqual(path.read_bytes(), source_bytes)

    def test_metadata_serialization_never_contains_path_or_source_bytes(self):
        path = self._save_image("private-photo.png", Image.new("RGB", (3, 2), "red"), "PNG")
        source_bytes = path.read_bytes()

        metadata = self.store.open_image(path)
        serialized = json.dumps(metadata.to_dict())

        self.assertNotIn(str(self.root), serialized)
        self.assertNotIn(source_bytes.hex(), serialized)
        self.assertEqual(set(metadata.to_dict()), {
            "id", "fileName", "widthPx", "heightPx", "colorMode", "bitDepth",
            "embeddedProfileName",
        })

    def test_image_ids_are_opaque_path_safe_and_unknown_ids_are_not_disclosed(self):
        path = self._save_image("portrait.jpg", Image.new("RGB", (2, 2)), "JPEG")
        metadata = self.store.open_image(path)

        self.assertRegex(metadata.id, r"^[0-9a-f]{32}$")
        with self.assertRaises(AgentError) as raised:
            self.store.get_metadata("../../private/portrait.jpg")

        self.assertEqual(raised.exception.code, "IMAGE_NOT_FOUND")
        self.assertNotIn(str(path), raised.exception.message)

    def test_expired_image_ids_are_rejected(self):
        now = [10.0]
        store = ImageStore(ttl_seconds=5, clock=lambda: now[0])
        path = self._save_image("portrait.jpg", Image.new("RGB", (2, 2)), "JPEG")
        metadata = store.open_image(path)
        now[0] = 15.0

        with self.assertRaises(AgentError) as raised:
            store.get_metadata(metadata.id)

        self.assertEqual(raised.exception.code, "IMAGE_EXPIRED")
        self.assertNotIn(str(path), raised.exception.message)

    def test_metadata_rejects_image_id_after_source_file_is_removed(self):
        path = self._save_image("portrait.jpg", Image.new("RGB", (2, 2)), "JPEG")
        metadata = self.store.open_image(path)
        path.unlink()

        with self.assertRaises(AgentError) as raised:
            self.store.get_metadata(metadata.id)

        self.assertEqual(raised.exception.code, "IMAGE_EXPIRED")
        self.assertNotIn(str(path), raised.exception.message)

    def test_rejects_files_over_100_mib_before_decoding(self):
        path = self.root / "large.png"
        with path.open("wb") as file:
            file.truncate(100 * 1024 * 1024 + 1)

        with self.assertRaises(AgentError) as raised:
            self.store.open_image(path)

        self.assertEqual(raised.exception.code, "IMAGE_TOO_LARGE")
        self.assertNotIn(str(path), raised.exception.message)

    def test_rejects_images_over_100_megapixels_from_header(self):
        path = self.root / "huge.png"
        path.write_bytes(_png_header(100_001, 1_000))

        with self.assertRaises(AgentError) as raised:
            self.store.open_image(path)

        self.assertEqual(raised.exception.code, "IMAGE_TOO_LARGE")

    def test_rejects_unsupported_and_invalid_image_files_without_path_disclosure(self):
        unsupported = self._save_image("photo.webp", Image.new("RGB", (2, 2)), "WEBP")
        invalid = self.root / "broken.jpg"
        invalid.write_bytes(b"not a JPEG")

        with self.assertRaises(AgentError) as raised:
            self.store.open_image(unsupported)
        self.assertEqual(raised.exception.code, "UNSUPPORTED_IMAGE")
        self.assertNotIn(str(unsupported), raised.exception.message)

        with self.assertRaises(AgentError) as raised:
            self.store.open_image(invalid)
        self.assertEqual(raised.exception.code, "INVALID_IMAGE")
        self.assertNotIn(str(invalid), raised.exception.message)

    def test_missing_image_file_is_rejected_without_path_disclosure(self):
        path = self.root / "missing.png"

        with self.assertRaises(AgentError) as raised:
            self.store.open_image(path)

        self.assertEqual(raised.exception.code, "IMAGE_NOT_FOUND")
        self.assertNotIn(str(path), raised.exception.message)

    def test_get_local_path_is_internal_mapping_and_not_metadata(self):
        path = self._save_image("portrait.png", Image.new("RGB", (2, 2)), "PNG")
        metadata = self.store.open_image(path)

        self.assertEqual(self.store.get_local_path(metadata.id), path)
        self.assertNotIn(str(path), json.dumps(metadata.to_dict()))


def _png_header(width, height):
    import struct
    import zlib

    signature = b"\x89PNG\r\n\x1a\n"
    payload = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)

    def chunk(name, data):
        body = name + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    return signature + chunk(b"IHDR", payload) + chunk(b"IDAT", b"") + chunk(b"IEND", b"")


def _rgb16_png(width, height):
    import struct
    import zlib

    def chunk(name, data):
        body = name + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    signature = b"\x89PNG\r\n\x1a\n"
    header = struct.pack(">IIBBBBB", width, height, 16, 2, 0, 0, 0)
    scanline = b"\x00" + b"\x00\x10\x00\x20\x00\x30" * width
    return (
        signature
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(scanline * height))
        + chunk(b"IEND", b"")
    )


if __name__ == "__main__":
    unittest.main()
