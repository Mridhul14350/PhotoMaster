"""Local SQLite storage for printer settings and terminal print history."""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from typing import Iterator

from .errors import AgentError
from .models import (
    ColorOwner,
    FitMode,
    OrientationMode,
    PrintJobStatus,
    PrintLogEntry,
    PrintJob,
    PageMargins,
    PrintSettings,
    RenderingIntent,
    is_valid_copy_count,
)


def _default_database_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    root = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    return root / "PhotoMaster" / "PrintAgent" / "state.sqlite3"


class StateStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else _default_database_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS printer_settings (
                    printer_name TEXT PRIMARY KEY,
                    settings_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS print_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    image_file_name TEXT NOT NULL,
                    printer_name TEXT NOT NULL,
                    paper_name TEXT NOT NULL,
                    profile_name TEXT,
                    job_status TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS print_queue_jobs (
                    job_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    job_json TEXT NOT NULL
                );
                """
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_settings(self, printer_name: str) -> PrintSettings | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT settings_json FROM printer_settings WHERE printer_name = ?",
                (printer_name,),
            ).fetchone()
        if row is None:
            return None

        payload = json.loads(row[0])
        copies = payload.get("copies", 1)
        if not is_valid_copy_count(copies):
            raise AgentError(
                "INVALID_PRINT_SETTINGS",
                "The saved number of copies must be a whole number from 1 to 99.",
                400,
            )
        margin_payload = payload.get("margins")
        if "margins" not in payload:
            margins = PageMargins()
        elif isinstance(margin_payload, dict) and set(margin_payload) == {
            "topMm", "rightMm", "bottomMm", "leftMm"
        }:
            margins = PageMargins(
                top_mm=margin_payload["topMm"],
                right_mm=margin_payload["rightMm"],
                bottom_mm=margin_payload["bottomMm"],
                left_mm=margin_payload["leftMm"],
            )
        else:
            raise AgentError("INVALID_PRINT_SETTINGS", "The saved print margins are invalid.", 400)
        return PrintSettings(
            printer_name=payload["printerName"],
            paper_size_id=payload["paperSizeId"],
            width_mm=payload["widthMm"],
            height_mm=payload["heightMm"],
            fit_mode=FitMode(payload["fitMode"]),
            media_type_id=payload["mediaTypeId"],
            quality_id=payload["qualityId"],
            borderless=payload["borderless"],
            profile_id=payload["profileId"],
            rendering_intent=RenderingIntent(payload["renderingIntent"]),
            color_owner=ColorOwner(payload["colorOwner"]),
            borderless_expansion_id=payload.get("borderlessExpansionId"),
            borderless_expansion_mm=payload.get("borderlessExpansionMm"),
            high_speed=payload.get("highSpeed"),
            color_mode_id=payload.get("colorModeId"),
            margins=margins,
            orientation_mode=(
                OrientationMode(payload["orientationMode"])
                if payload.get("orientationMode") is not None
                else None
            ),
            copies=copies,
        )

    def save_settings(self, printer_name: str, settings: PrintSettings) -> None:
        if printer_name != settings.printer_name:
            raise AgentError(
                "PRINTER_SETTINGS_MISMATCH",
                "Settings must match the selected printer.",
                400,
            )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO printer_settings (printer_name, settings_json)
                VALUES (?, ?)
                ON CONFLICT(printer_name) DO UPDATE SET settings_json = excluded.settings_json
                """,
                (printer_name, json.dumps(settings.to_dict(), separators=(",", ":"))),
            )

    def add_print_log(self, entry: PrintLogEntry) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO print_logs (
                    timestamp, image_file_name, printer_name, paper_name,
                    profile_name, job_status
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.timestamp,
                    PureWindowsPath(entry.image_file_name.replace("/", "\\")).name,
                    entry.printer_name,
                    entry.paper_name,
                    entry.profile_name,
                    entry.job_status.value,
                ),
            )

    def list_print_logs(self) -> list[PrintLogEntry]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT timestamp, image_file_name, printer_name, paper_name,
                       profile_name, job_status
                FROM print_logs
                ORDER BY id ASC
                """
            ).fetchall()
        return [
            PrintLogEntry(
                timestamp,
                image_file_name,
                printer_name,
                paper_name,
                profile_name,
                PrintJobStatus(job_status),
            )
            for (
                timestamp,
                image_file_name,
                printer_name,
                paper_name,
                profile_name,
                job_status,
            ) in rows
        ]

    def save_queue_job(self, job: PrintJob) -> None:
        if job.created_at is None:
            raise AgentError("INVALID_PRINT_JOB", "The queue job timestamp is missing.", 400)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO print_queue_jobs (job_id, created_at, job_json)
                VALUES (?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    created_at = excluded.created_at,
                    job_json = excluded.job_json
                """,
                (
                    job.id,
                    job.created_at,
                    json.dumps(job.to_dict(), separators=(",", ":")),
                ),
            )

    def get_queue_job(self, job_id: str) -> PrintJob | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT job_json FROM print_queue_jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
        return _queue_job_from_json(row[0]) if row is not None else None

    def list_queue_jobs(self, limit: int = 50) -> list[PrintJob]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT job_json FROM print_queue_jobs
                ORDER BY created_at DESC, job_id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [_queue_job_from_json(row[0]) for row in rows]


def _queue_job_from_json(value: str) -> PrintJob:
    payload = json.loads(value)
    return PrintJob(
        id=payload["id"],
        status=PrintJobStatus(payload["status"]),
        progress_percent=payload["progressPercent"],
        can_cancel=payload["canCancel"],
        error_message=payload.get("errorMessage"),
        printer_name=payload.get("printerName"),
        image_summary=payload.get("imageSummary"),
        created_at=payload.get("createdAt"),
        submitted_at=payload.get("submittedAt"),
        spooler_job_id=payload.get("spoolerJobId"),
        can_pause=payload.get("canPause", False),
        can_resume=payload.get("canResume", False),
        status_message=payload.get("statusMessage"),
    )
