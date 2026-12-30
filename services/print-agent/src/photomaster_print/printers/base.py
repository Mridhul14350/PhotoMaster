"""Printer adapter contract and capability-validated settings service."""

from abc import ABC, abstractmethod
from dataclasses import replace

from ..errors import AgentError
from ..models import (
    ColorOwner,
    PrintSettings,
    PrinterCapabilities,
    PrinterSummary,
)
from ..storage import StateStore


class PrinterAdapter(ABC):
    @abstractmethod
    def list_printers(self) -> list[PrinterSummary]:
        raise NotImplementedError

    @abstractmethod
    def get_capabilities(self, printer_name: str) -> PrinterCapabilities:
        raise NotImplementedError

    @abstractmethod
    def get_settings(self, printer_name: str) -> PrintSettings:
        raise NotImplementedError

    @abstractmethod
    def apply_settings(self, printer_name: str, settings: PrintSettings) -> None:
        raise NotImplementedError


class PrinterService:
    def __init__(self, adapter: PrinterAdapter, store: StateStore) -> None:
        self.adapter = adapter
        self.store = store

    def list_printers(self) -> list[PrinterSummary]:
        return self.adapter.list_printers()

    def get_capabilities(self, printer_name: str) -> PrinterCapabilities:
        self._require_printer(printer_name)
        return self._agent_capabilities(printer_name)

    def get_settings(self, printer_name: str | None = None) -> PrintSettings:
        selected_name = self._resolve_printer_name(printer_name)
        saved = self.store.get_settings(selected_name)
        if saved is not None:
            return replace(saved, borderless=False)

        settings = self.adapter.get_settings(selected_name)
        if settings.printer_name != selected_name or settings.color_owner is not ColorOwner.DRIVER:
            raise AgentError(
                "PRINTER_SETTINGS_UNAVAILABLE",
                "Driver-managed settings are unavailable for this printer.",
                503,
            )
        return replace(settings, borderless=False)

    def save_settings(self, printer_name: str, settings: PrintSettings) -> None:
        self._require_printer(printer_name)
        if settings.printer_name != printer_name:
            raise AgentError(
                "PRINTER_SETTINGS_MISMATCH",
                "Settings must match the selected printer.",
                400,
            )

        capabilities = self._agent_capabilities(printer_name)
        paper = next(
            (option for option in capabilities.paper_sizes if option.id == settings.paper_size_id),
            None,
        )
        supported = (
            paper is not None
            and paper.width_mm is not None
            and paper.height_mm is not None
            and (
                (
                    settings.width_mm == paper.width_mm
                    and settings.height_mm == paper.height_mm
                )
                or (
                    settings.width_mm == paper.height_mm
                    and settings.height_mm == paper.width_mm
                )
            )
            and any(option.id == settings.media_type_id for option in capabilities.media_types)
            and any(option.id == settings.quality_id for option in capabilities.quality_levels)
            and (not settings.borderless or capabilities.supports_borderless)
            and settings.color_owner is ColorOwner.DRIVER
            and ColorOwner.DRIVER in capabilities.color_owners
        )
        if not supported:
            raise AgentError(
                "UNSUPPORTED_PRINT_SETTINGS",
                "One or more selected settings are not supported by this printer.",
                400,
            )

        self.adapter.apply_settings(printer_name, settings)
        self.store.save_settings(printer_name, settings)

    def _agent_capabilities(self, printer_name: str) -> PrinterCapabilities:
        return replace(
            self.adapter.get_capabilities(printer_name),
            supports_borderless=False,
        )

    def _require_printer(self, printer_name: str) -> None:
        if not any(printer.name == printer_name for printer in self.adapter.list_printers()):
            raise AgentError("PRINTER_NOT_FOUND", "Printer was not found.", 404)

    def _resolve_printer_name(self, printer_name: str | None) -> str:
        printers = self.adapter.list_printers()
        if printer_name is not None:
            if any(printer.name == printer_name for printer in printers):
                return printer_name
            raise AgentError("PRINTER_NOT_FOUND", "Printer was not found.", 404)

        default = next((printer.name for printer in printers if printer.is_default), None)
        if default is None:
            raise AgentError(
                "DEFAULT_PRINTER_NOT_AVAILABLE",
                "No installed default printer is available.",
                503,
            )
        return default
