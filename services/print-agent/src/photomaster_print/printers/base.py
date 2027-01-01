"""Printer adapter contract and capability-validated settings service."""

from abc import ABC, abstractmethod
from dataclasses import replace
import math

from ..errors import AgentError
from ..models import (
    ColorOwner,
    PrintSettings,
    PrinterCapabilities,
    PrinterSummary,
)
from ..storage import StateStore


def borderless_selection_supported(
    capabilities: PrinterCapabilities,
    settings: PrintSettings,
) -> bool:
    if not settings.borderless:
        return (
            settings.borderless_expansion_id is None
            and settings.borderless_expansion_mm is None
        )
    if (
        not capabilities.supports_borderless
        or settings.paper_size_id != capabilities.borderless_paper_size_id
        or settings.media_type_id != capabilities.borderless_media_type_id
        or not isinstance(settings.borderless_expansion_id, str)
        or isinstance(settings.borderless_expansion_mm, bool)
        or not isinstance(settings.borderless_expansion_mm, (int, float))
    ):
        return False
    return any(
        option.id == settings.borderless_expansion_id
        and option.amount_mm is not None
        and option.amount_mm == settings.borderless_expansion_mm
        for option in capabilities.borderless_expansions
    )


def high_speed_selection_supported(
    capabilities: PrinterCapabilities,
    settings: PrintSettings,
) -> bool:
    return settings.high_speed is None or (
        isinstance(settings.high_speed, bool)
        and capabilities.high_speed is not None
    )


def color_mode_selection_supported(
    capabilities: PrinterCapabilities,
    settings: PrintSettings,
) -> bool:
    if settings.color_mode_id is None:
        return True
    color_mode = capabilities.color_mode
    if color_mode is None or not isinstance(settings.color_mode_id, str):
        return False
    has_color = any(option.semantic_label == "Color" for option in color_mode.modes)
    has_black_and_white = any(
        option.semantic_label == "Black and white"
        for option in color_mode.modes
    )
    return (
        has_color
        and has_black_and_white
        and any(option.id == settings.color_mode_id for option in color_mode.modes)
    )


class PrinterAdapter(ABC):
    @abstractmethod
    def list_printers(self) -> list[PrinterSummary]:
        raise NotImplementedError

    @abstractmethod
    def get_capabilities(
        self,
        printer_name: str,
        paper_size_id: str | None = None,
        media_type_id: str | None = None,
    ) -> PrinterCapabilities:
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

    def get_capabilities(
        self,
        printer_name: str,
        paper_size_id: str | None = None,
        media_type_id: str | None = None,
    ) -> PrinterCapabilities:
        self._require_printer(printer_name)
        self._validate_capability_context(paper_size_id, media_type_id)
        return self._agent_capabilities(printer_name, paper_size_id, media_type_id)

    def get_settings(self, printer_name: str | None = None) -> PrintSettings:
        selected_name = self._resolve_printer_name(printer_name)
        saved = self.store.get_settings(selected_name)
        if saved is not None:
            capabilities = self._agent_capabilities(
                selected_name,
                saved.paper_size_id,
                saved.media_type_id,
            )
            borderless_supported = borderless_selection_supported(capabilities, saved)
            high_speed_supported = high_speed_selection_supported(capabilities, saved)
            color_mode_supported = color_mode_selection_supported(capabilities, saved)
            if not color_mode_supported:
                raise AgentError(
                    "UNSUPPORTED_PRINT_SETTINGS",
                    "The selected color mode is not supported for the selected paper and media.",
                    400,
                )
            if not borderless_supported or not high_speed_supported:
                if not high_speed_supported and saved.high_speed is not None:
                    saved = replace(saved, high_speed=None)
                    self.store.save_settings(selected_name, saved)
                return replace(
                    saved,
                    borderless=saved.borderless if borderless_supported else False,
                    borderless_expansion_id=(
                        saved.borderless_expansion_id if borderless_supported else None
                    ),
                    borderless_expansion_mm=(
                        saved.borderless_expansion_mm if borderless_supported else None
                    ),
                    high_speed=saved.high_speed if high_speed_supported else None,
                )
            return saved

        settings = self.adapter.get_settings(selected_name)
        if settings.printer_name != selected_name or settings.color_owner is not ColorOwner.DRIVER:
            raise AgentError(
                "PRINTER_SETTINGS_UNAVAILABLE",
                "Driver-managed settings are unavailable for this printer.",
                503,
            )
        capabilities = self._agent_capabilities(
            selected_name,
            settings.paper_size_id,
            settings.media_type_id,
        )
        borderless_supported = borderless_selection_supported(capabilities, settings)
        high_speed_supported = high_speed_selection_supported(capabilities, settings)
        if not borderless_supported or not high_speed_supported:
            return replace(
                settings,
                borderless=settings.borderless if borderless_supported else False,
                borderless_expansion_id=(
                    settings.borderless_expansion_id if borderless_supported else None
                ),
                borderless_expansion_mm=(
                    settings.borderless_expansion_mm if borderless_supported else None
                ),
                high_speed=settings.high_speed if high_speed_supported else None,
            )
        return settings

    def save_settings(self, printer_name: str, settings: PrintSettings) -> None:
        self._require_printer(printer_name)
        if settings.printer_name != printer_name:
            raise AgentError(
                "PRINTER_SETTINGS_MISMATCH",
                "Settings must match the selected printer.",
                400,
            )

        capabilities = self._agent_capabilities(
            printer_name,
            settings.paper_size_id,
            settings.media_type_id,
        )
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
            and borderless_selection_supported(capabilities, settings)
            and high_speed_selection_supported(capabilities, settings)
            and color_mode_selection_supported(capabilities, settings)
            and settings.color_owner is ColorOwner.DRIVER
            and ColorOwner.DRIVER in capabilities.color_owners
        )
        if not supported:
            if (
                settings.high_speed is not None
                and not high_speed_selection_supported(capabilities, settings)
            ):
                message = (
                    "High speed / bidirectional printing is not supported for the selected paper and media."
                )
            elif (
                settings.color_mode_id is not None
                and not color_mode_selection_supported(capabilities, settings)
            ):
                message = (
                    "The selected color mode is not supported for the selected paper and media."
                )
            elif (
                settings.borderless
                or settings.borderless_expansion_id is not None
                or settings.borderless_expansion_mm is not None
            ):
                message = (
                    "Borderless printing or its expansion is not supported for the selected paper and media."
                )
            else:
                message = "One or more selected settings are not supported by this printer."
            raise AgentError("UNSUPPORTED_PRINT_SETTINGS", message, 400)

        self.adapter.apply_settings(printer_name, settings)
        self.store.save_settings(printer_name, settings)

    def _agent_capabilities(
        self,
        printer_name: str,
        paper_size_id: str | None = None,
        media_type_id: str | None = None,
    ) -> PrinterCapabilities:
        capabilities = self.adapter.get_capabilities(
            printer_name,
            paper_size_id,
            media_type_id,
        )
        supported_options = [
            option
            for option in capabilities.borderless_expansions
            if option.amount_mm is not None
            and isinstance(option.amount_mm, (int, float))
            and not isinstance(option.amount_mm, bool)
            and math.isfinite(option.amount_mm)
            and option.amount_mm > 0
        ]
        profile_supported = (
            capabilities.borderless_paper_size_id is not None
            and any(
                option.id == capabilities.borderless_paper_size_id
                for option in capabilities.paper_sizes
            )
            and capabilities.borderless_media_type_id is not None
            and any(
                option.id == capabilities.borderless_media_type_id
                for option in capabilities.media_types
            )
            and bool(supported_options)
        )
        return replace(
            capabilities,
            supports_borderless=capabilities.supports_borderless and profile_supported,
            borderless_expansions=(
                supported_options if profile_supported else []
            ),
            default_borderless_expansion_id=(
                capabilities.default_borderless_expansion_id
                if profile_supported
                else None
            ),
            borderless_default=(
                capabilities.borderless_default if profile_supported else False
            ),
        )

    @staticmethod
    def _validate_capability_context(
        paper_size_id: str | None,
        media_type_id: str | None,
    ) -> None:
        if paper_size_id is None and media_type_id is None:
            return
        if (
            not isinstance(paper_size_id, str)
            or not paper_size_id
            or not isinstance(media_type_id, str)
            or not media_type_id
        ):
            raise AgentError(
                "INVALID_CAPABILITY_CONTEXT",
                "A paper size and media type must both be selected.",
                400,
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
