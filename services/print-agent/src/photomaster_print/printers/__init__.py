"""Installed printer discovery and settings adapters."""

from .base import PrinterAdapter, PrinterService
from .windows import WindowsPrinterAdapter

__all__ = ["PrinterAdapter", "PrinterService", "WindowsPrinterAdapter"]
