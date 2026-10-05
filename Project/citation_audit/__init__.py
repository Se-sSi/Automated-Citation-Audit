"""Find every paper a PDF cites, and where to download it."""

from __future__ import annotations

from .config import ModelTarget, Settings, load
from .errors import (
    CitationAuditError,
    ConfigurationError,
    ModelRequestError,
    OutputError,
    PdfExtractionError,
)
from .llm_client import OpenAIChatBackend
from .model_router import ModelRouter, ModelSwitch
from .models import (
    CitationList,
    RawCitation,
    Resolution,
    ResolvedCitation,
)
from .pipeline import DEFAULT_CITATION_PROMPT, audit_pdf, default_output_path
from .report import render_report
from .resolve import CrossrefResolver

__version__ = "1.0.0"

__all__ = [
    "DEFAULT_CITATION_PROMPT",
    "CitationAuditError",
    "CitationList",
    "ConfigurationError",
    "CrossrefResolver",
    "ModelRequestError",
    "ModelRouter",
    "ModelSwitch",
    "ModelTarget",
    "OpenAIChatBackend",
    "OutputError",
    "PdfExtractionError",
    "RawCitation",
    "Resolution",
    "ResolvedCitation",
    "Settings",
    "audit_pdf",
    "default_output_path",
    "load",
    "render_report",
]
