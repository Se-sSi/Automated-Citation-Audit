"""Find every paper a PDF cites, and where to download it."""

from __future__ import annotations

from .errors import (
    CitationAuditError,
    ModelRequestError,
    OutputError,
    PdfExtractionError,
)
from .llm_client import ChatBackend, OpenAIChatBackend
from .models import (
    CitationList,
    RawCitation,
    Resolution,
    ResolvedCitation,
)
from .pipeline import DEFAULT_CITATION_PROMPT, audit_pdf, default_output_path
from .report import render_report
from .resolve import CrossrefResolver, LinkResolver

__version__ = "1.0.0"

__all__ = [
    "DEFAULT_CITATION_PROMPT",
    "ChatBackend",
    "CitationAuditError",
    "CitationList",
    "CrossrefResolver",
    "LinkResolver",
    "ModelRequestError",
    "OpenAIChatBackend",
    "OutputError",
    "PdfExtractionError",
    "RawCitation",
    "Resolution",
    "ResolvedCitation",
    "audit_pdf",
    "default_output_path",
    "render_report",
]