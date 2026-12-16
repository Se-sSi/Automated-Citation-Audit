"""Find every work a PDF cites, and check each reference against a catalogue.

Two public functions, run in order: ``extract_citations_to_json`` copies each
bibliography entry out of a PDF exactly as printed, and ``resolve_single_citation``
checks one of those entries against Crossref, OpenAlex or OpenLibrary and reports what
the authoritative record says. ``main.py`` runs both and is the simplest way to use the
package.
"""

from __future__ import annotations

from .config import ModelTarget, Settings, load
from .errors import (
    CitationAuditError,
    ConfigurationError,
    ModelAnswerError,
    ModelRequestError,
    OutputError,
    PdfExtractionError,
    RequestTooLargeError,
    TruncatedResponseError,
)
from .extract import extract_citations_to_json
from .model_router import ModelRouter, ModelSwitch
from .models import (
    CitationItem,
    CitationList,
    RawCitation,
    Resolution,
    extracted_payload,
    lookup_payload,
)
from .resolve import CrossrefResolver
from .verify import resolve_single_citation

__version__ = "1.0.0"

__all__ = [
    "CitationAuditError",
    "CitationItem",
    "CitationList",
    "ConfigurationError",
    "CrossrefResolver",
    "ModelAnswerError",
    "ModelRequestError",
    "ModelRouter",
    "ModelSwitch",
    "ModelTarget",
    "OutputError",
    "PdfExtractionError",
    "RawCitation",
    "RequestTooLargeError",
    "Resolution",
    "Settings",
    "TruncatedResponseError",
    "extract_citations_to_json",
    "extracted_payload",
    "load",
    "lookup_payload",
    "resolve_single_citation",
]
