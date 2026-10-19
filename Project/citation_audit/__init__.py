"""Find every paper a PDF cites, and where to download it."""

from __future__ import annotations

from .config import ModelTarget, Settings, load
from .errors import (
    CitationAuditError,
    ConfigurationError,
    ModelRequestError,
    OutputError,
    PdfExtractionError,
    TruncatedResponseError,
)
from .extract import DEFAULT_CITATION_PROMPT, extract_citations_to_json
from .llm_client import OpenAIChatBackend
from .model_router import ModelRouter, ModelSwitch
from .models import (
    CitationItem,
    CitationList,
    RawCitation,
    Resolution,
    ResolvedCitation,
)
from .pipeline import audit_pdf, default_output_path
from .report import render_report
from .resolve import CrossrefResolver
from .verify import resolve_single_citation

__version__ = "1.0.0"

__all__ = [
    "DEFAULT_CITATION_PROMPT",
    "CitationAuditError",
    "CitationItem",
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
    "TruncatedResponseError",
    "audit_pdf",
    "default_output_path",
    "extract_citations_to_json",
    "load",
    "render_report",
    "resolve_single_citation",
]
