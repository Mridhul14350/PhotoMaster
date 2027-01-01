import json
import unittest

from photomaster_print.errors import AgentError
from photomaster_print.models import (
    ColorOwner,
    FitMode,
    ImageMetadata,
    PaperSizeOption,
    PreviewResult,
    PrintJob,
    PrintJobStatus,
    PrintLogEntry,
    PrintOption,
    PrintPreset,
    PrintSettings,
    PrinterCapabilities,
    PrinterSummary,
    Profile,
    RenderingIntent,
)


class ModelContractTests(unittest.TestCase):
    def test_print_settings_use_exact_json_fields_and_enum_values(self):
        settings = PrintSettings(
            printer_name="Photo Printer",
            paper_size_id="a4",
            width_mm=210,
            height_mm=297,
            fit_mode=FitMode.FILL,
            media_type_id="plain",
            quality_id="high",
            borderless=False,
            profile_id=None,
            rendering_intent=RenderingIntent.RELATIVE_COLORIMETRIC,
            color_owner=ColorOwner.DRIVER,
        )

        self.assertEqual(
            settings.to_dict(),
            {
                "printerName": "Photo Printer",
                "paperSizeId": "a4",
                "widthMm": 210,
                "heightMm": 297,
                "fitMode": "fill",
                "mediaTypeId": "plain",
                "qualityId": "high",
                "borderless": False,
                "profileId": None,
                "renderingIntent": "relative_colorimetric",
                "colorOwner": "driver",
                "copies": 1,
                "margins": {
                    "topMm": 0.0,
                    "rightMm": 0.0,
                    "bottomMm": 0.0,
                    "leftMm": 0.0,
                },
            },
        )

    def test_all_shared_models_serialize_to_the_typescript_shapes(self):
        settings = PrintSettings(
            "printer",
            "paper",
            100,
            150,
            FitMode.FIT,
            "plain",
            "normal",
            True,
            "profile-1",
            RenderingIntent.PERCEPTUAL,
            ColorOwner.APP,
        )
        models = [
            (
                ImageMetadata("img-1", "photo.jpg", 4000, 6000, "RGB", 8, None),
                {
                    "id": "img-1",
                    "fileName": "photo.jpg",
                    "widthPx": 4000,
                    "heightPx": 6000,
                    "colorMode": "RGB",
                    "bitDepth": 8,
                    "embeddedProfileName": None,
                },
            ),
            (PrinterSummary("printer", True), {"name": "printer", "isDefault": True}),
            (
                PaperSizeOption("a4", "A4", 210, 297),
                {"id": "a4", "label": "A4", "widthMm": 210, "heightMm": 297},
            ),
            (
                PaperSizeOption("unknown", "Unknown", None, None),
                {"id": "unknown", "label": "Unknown", "widthMm": None, "heightMm": None},
            ),
            (
                PrinterCapabilities(
                    [PaperSizeOption("a4", "A4", 210, 297)],
                    [PrintOption("plain", "Plain")],
                    [PrintOption("normal", "Normal")],
                    True,
                    [ColorOwner.DRIVER],
                ),
                {
                    "paperSizes": [{"id": "a4", "label": "A4", "widthMm": 210, "heightMm": 297}],
                    "mediaTypes": [{"id": "plain", "label": "Plain"}],
                    "qualityLevels": [{"id": "normal", "label": "Normal"}],
                    "supportsBorderless": True,
                    "colorOwners": ["driver"],
                },
            ),
            (
                PreviewResult("data:image/png;base64,AA==", 300, [], ["warning"], "rev-1", False),
                {
                    "previewDataUrl": "data:image/png;base64,AA==",
                    "ppi": 300,
                    "gamutWarnings": [],
                    "warnings": ["warning"],
                    "settingsRevision": "rev-1",
                    "softProofApplied": False,
                    "hardMarginsMm": None,
                },
            ),
            (
                Profile("profile-1", "My profile", None, "A4"),
                {"id": "profile-1", "name": "My profile", "printerName": None, "paperName": "A4"},
            ),
            (
                PrintPreset("preset-1", "My preset", settings),
                {"id": "preset-1", "name": "My preset", "settings": settings.to_dict()},
            ),
            (
                PrintJob("job-1", PrintJobStatus.QUEUED, 0, True),
                {
                    "id": "job-1",
                    "status": "queued",
                    "progressPercent": 0,
                    "canCancel": True,
                    "canPause": False,
                    "canResume": False,
                },
            ),
            (
                PrintJob("job-2", PrintJobStatus.FAILED, 100, False, "Driver error"),
                {
                    "id": "job-2",
                    "status": "failed",
                    "progressPercent": 100,
                    "canCancel": False,
                    "canPause": False,
                    "canResume": False,
                    "errorMessage": "Driver error",
                },
            ),
            (
                PrintLogEntry(
                    "2026-12-31T00:00:00+00:00",
                    "photo.jpg",
                    "printer",
                    "A4",
                    None,
                    PrintJobStatus.COMPLETED,
                ),
                {
                    "timestamp": "2026-12-31T00:00:00+00:00",
                    "imageFileName": "photo.jpg",
                    "printerName": "printer",
                    "paperName": "A4",
                    "profileName": None,
                    "jobStatus": "completed",
                },
            ),
        ]

        for model, expected in models:
            with self.subTest(model=type(model).__name__):
                self.assertEqual(json.loads(json.dumps(model.to_dict())), expected)

    def test_enum_values_match_the_typescript_contract(self):
        self.assertEqual([value.value for value in FitMode], ["fit", "fill", "stretch"])
        self.assertEqual(
            [value.value for value in RenderingIntent],
            ["perceptual", "relative_colorimetric", "saturation", "absolute_colorimetric"],
        )
        self.assertEqual([value.value for value in ColorOwner], ["app", "driver"])
        self.assertEqual(
            [value.value for value in PrintJobStatus],
            ["queued", "printing", "paused", "completed", "failed", "cancelled", "unknown"],
        )

    def test_agent_error_contains_http_status_and_structured_api_body(self):
        error = AgentError("HANDOFF_EXPIRED", "The handoff ticket has expired.", 401)

        self.assertEqual(error.code, "HANDOFF_EXPIRED")
        self.assertEqual(error.message, "The handoff ticket has expired.")
        self.assertEqual(error.status, 401)
        self.assertEqual(
            error.to_dict(),
            {
                "error": {
                    "code": "HANDOFF_EXPIRED",
                    "message": "The handoff ticket has expired.",
                }
            },
        )


if __name__ == "__main__":
    unittest.main()
