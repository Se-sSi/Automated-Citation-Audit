"""Exceptions raised by the citation audit pipeline."""

from __future__ import annotations


class CitationAuditError(Exception):
    """Base class for every error this package raises deliberately."""


class PdfExtractionError(CitationAuditError):
    """The PDF could not be read."""


class ModelRequestError(CitationAuditError):
    """The language model call failed or returned nothing usable."""


class ConfigurationError(CitationAuditError):
    """A setting is missing, or still holds an example value."""


class OutputError(CitationAuditError):
    """The report could not be written."""