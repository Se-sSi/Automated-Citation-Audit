"""Exceptions raised by the citation audit package."""

from __future__ import annotations


class CitationAuditError(Exception):
    """Base class for every error this package raises deliberately."""


class PdfExtractionError(CitationAuditError):
    """The PDF could not be read."""


class ModelRequestError(CitationAuditError):
    """The language model call failed or returned nothing usable."""


class TruncatedResponseError(ModelRequestError):
    """The model hit its output limit mid-answer, so the payload is incomplete.

    Raised instead of ModelRequestError so callers can split the input into
    smaller pieces and try again rather than losing the tail of a citation list.
    """


class RequestTooLargeError(ModelRequestError):
    """The request exceeded the provider's token or context allowance.

    Raised instead of ModelRequestError so the caller splits the pages and retries;
    switching to another model would only send the same oversized request again.
    """


class ModelAnswerError(ModelRequestError):
    """The model answered, but not with a usable citation list.

    Raised instead of ModelRequestError when the fault belongs to that model rather
    than to the request: it spent its whole answer allowance thinking, refused, or
    returned something that did not match the schema. Another model may do better,
    so the router tries the next one instead of ending the run here.
    """


class ConfigurationError(CitationAuditError):
    """A setting is missing, or still holds an example value."""


class OutputError(CitationAuditError):
    """The output file could not be written."""