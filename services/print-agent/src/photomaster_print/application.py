"""Composition of application services exposed by the local API."""

from dataclasses import dataclass

from .images import FileDialog, ImageStore
from .imaging.preview import PreviewRenderer
from .jobs import JobService
from .printers.base import PrinterService
from .storage import StateStore


@dataclass
class AgentApplication:
    state_store: StateStore
    printers: PrinterService
    images: ImageStore
    previews: PreviewRenderer
    jobs: JobService
    file_dialog: FileDialog
