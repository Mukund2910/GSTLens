from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from gst_ia_core.models.invoice import InvoiceRecord


class BaseParser(ABC):
    """Abstract base for all GST document parsers."""

    @abstractmethod
    def parse(self, file_path: Path) -> list[InvoiceRecord]:
        """Parse a file and return a list of InvoiceRecords.

        Raises ErrorCode-specific exceptions on parse failure.
        """
