import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from photomaster_print.models import (
    ColorOwner,
    FitMode,
    PrintJobStatus,
    PrintLogEntry,
    PrintSettings,
    RenderingIntent,
)
from photomaster_print.storage import StateStore


def settings(printer_name="Photo Printer"):
    return PrintSettings(
        printer_name,
        "photo-4x6",
        101.6,
        152.4,
        FitMode.FIT,
        "photo-paper",
        "high",
        False,
        "profile-local",
        RenderingIntent.PERCEPTUAL,
        ColorOwner.DRIVER,
    )


class StateStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Path(self.temp_dir.name) / "state.sqlite3"
        self.store = StateStore(self.database)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_settings_are_absent_before_being_saved(self):
        self.assertIsNone(self.store.get_settings("Photo Printer"))

    def test_settings_round_trip_by_exact_printer_name(self):
        expected = settings()
        expected.copies = 4
        self.store.save_settings(expected.printer_name, expected)

        self.assertEqual(self.store.get_settings(expected.printer_name), expected)
        self.assertIsNone(self.store.get_settings("photo printer"))

    def test_legacy_saved_settings_default_to_one_copy(self):
        saved = settings()
        self.store.save_settings(saved.printer_name, saved)
        with closing(sqlite3.connect(self.database)) as connection:
            row = connection.execute(
                "SELECT settings_json FROM printer_settings WHERE printer_name = ?",
                (saved.printer_name,),
            ).fetchone()
            payload = json.loads(row[0])
            payload.pop("copies")
            connection.execute(
                "UPDATE printer_settings SET settings_json = ? WHERE printer_name = ?",
                (json.dumps(payload), saved.printer_name),
            )
            connection.commit()

        self.assertEqual(self.store.get_settings(saved.printer_name).copies, 1)

    def test_print_logs_keep_append_order(self):
        entries = [
            PrintLogEntry(
                f"2026-12-31T00:0{index}:00+00:00",
                f"photo-{index}.jpg",
                "Photo Printer",
                "4x6",
                None,
                PrintJobStatus.COMPLETED,
            )
            for index in range(2)
        ]
        for entry in entries:
            self.store.add_print_log(entry)

        self.assertEqual(self.store.list_print_logs(), entries)

    def test_print_log_stores_only_the_image_file_name(self):
        self.store.add_print_log(
            PrintLogEntry(
                "2026-12-31T00:00:00+00:00",
                r"C:\Users\private\photo.jpg",
                "Photo Printer",
                "4x6",
                None,
                PrintJobStatus.COMPLETED,
            )
        )

        stored = self.store.list_print_logs()[0].image_file_name
        self.assertEqual(stored, "photo.jpg")

    def test_database_contains_only_settings_and_print_log_fields(self):
        self.store.save_settings("Photo Printer", settings())
        self.store.add_print_log(
            PrintLogEntry(
                "2026-12-31T00:00:00+00:00",
                "photo.jpg",
                "Photo Printer",
                "4x6",
                None,
                PrintJobStatus.COMPLETED,
            )
        )

        with closing(sqlite3.connect(self.database)) as connection:
            stored = " ".join(
                str(value)
                for row in connection.execute(
                    "SELECT settings_json FROM printer_settings"
                )
                for value in row
            )
            stored += " " + " ".join(
                str(value)
                for row in connection.execute(
                    "SELECT image_file_name, printer_name, paper_name, profile_name, "
                    "job_status FROM print_logs"
                )
                for value in row
            )

        self.assertNotIn(str(self.temp_dir.name), stored)
        self.assertNotIn("session-token", stored)
        self.assertNotIn("password", stored)


if __name__ == "__main__":
    unittest.main()
