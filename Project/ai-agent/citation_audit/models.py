"""Schemas for extracted citations and for their resolved links."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RawCitation(BaseModel):
    """One reference as read out of the PDF by the model."""

    model_config = ConfigDict(extra="ignore")

    title: str = Field(
        default="",
        description=(
            "Title of the cited work, exactly as printed. Empty string if no title"
            " could be read. No surrounding Markdown emphasis."
        ),
    )
    authors: list[str] = Field(
        default_factory=list,
        description=(
            "Every printed author name, in citation order, one name per item. Keep"
            " given names and initials; never a surname-only list and never a name"
            " that is not printed. The list holds people's names only: never 'and',"
            " '&' or 'et al.'."
        ),
    )
    year: int | None = Field(
        default=None,
        description="Four-digit publication year, or null if absent or unparseable.",
    )
    venue: str = Field(
        default="",
        description=(
            "Journal, conference or publisher name only, exactly as printed. No"
            " volume, issue, page numbers or year. Empty string if unknown."
        ),
    )
    doi: str = Field(
        default="",
        description="DOI exactly as printed in the PDF, or empty string if none.",
    )
    url: str = Field(
        default="",
        description=(
            "A URL printed in the reference entry, such as an arXiv or publisher"
            " link. Empty string if none is printed. Never an invented link."
        ),
    )
    raw_reference_text: str = Field(
        default="",
        description=(
            "The reference entry copied verbatim from the PDF. When the entry is"
            " numbered, start with its printed bracketed number like '[1] Some"
            " title...'; when it is not, start with the entry's first printed"
            " character and never add a number. No leading dash, bullet or"
            " blockquote marker."
        ),
    )


class CitationList(BaseModel):
    """The model's whole answer for one chunk of pages."""

    model_config = ConfigDict(extra="ignore")

    citations: list[RawCitation] = Field(default_factory=list)


class Resolution(BaseModel):
    """The verified link for one citation, or the reason there isn't one."""

    doi: str = ""
    doi_url: str = ""
    landing_url: str = ""
    oa_pdf_url: str = ""
    isbn: str = ""
    confidence: float = 0.0
    matched_fields: list[str] = Field(default_factory=list)
    resolved_via: str = ""
    note: str = ""
    is_guess: bool = False

    # Where the accepted record came from, how it was found, and what kind of work it
    # is. Function two copies these into the lookup fields, so the resolver that
    # actually made the call decides them and the note writer only reports them.
    database: str = ""
    method: str = ""
    terms: str = ""
    reference_type: str = ""

    # What the catalogue record itself says. Kept separate from the citation because
    # the two are compared: the difference is what a caller reports as a correction.
    record_title: str = ""
    record_authors: list[str] = Field(default_factory=list)
    record_year: int | None = None
    record_venue: str = ""

    @property
    def linked(self) -> bool:
        return bool(self.doi or self.oa_pdf_url or self.isbn)


class CitationItem(BaseModel):
    """One citation in the interchange format used by the two public functions.

    Function one fills the printed fields from the PDF and writes them under the
    `extracted*` keys. Function two replaces them with what the catalogue record says
    and writes that under the `lookup*` keys. Both files are objects keyed by the
    citation id, so the printed and looked-up views of one reference sit at the same
    key and can be compared directly.

    `raw_text` carries the entry verbatim before a lookup and the audit note after
    one. The lookup metadata is empty until function two finds a record; an entry
    that matched nothing keeps every record field blank rather than repeating the
    printed values, which are already in extracted.json.
    """

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    id: str = ""
    name: str = ""
    authors: str = ""
    year: str = ""
    venue: str = ""
    source: str = ""
    raw_text: str = ""
    lookup_database: str = ""
    lookup_method: str = ""
    lookup_terms: str = ""
    lookup_confidence: float | None = None
    reference_type: str = ""

    def to_extracted_dict(self) -> dict[str, Any]:
        """The printed view, as written to one entry of extracted.json."""
        return {
            "extractedName": self.name,
            "extractedAuthors": self.authors,
            "extractedYear": self.year,
            "extractedVenue": self.venue,
            "extractedSource": self.source,
            "extractedRawText": self.raw_text,
        }

    def to_lookup_dict(self) -> dict[str, Any]:
        """The catalogue view, as written to one entry of lookup.json."""
        return {
            "lookupName": self.name,
            "lookupAuthors": self.authors,
            "lookupYear": self.year,
            "lookupVenue": self.venue,
            "lookupSource": self.source,
            "lookupInfo": self.raw_text,
            "lookupDatabase": self.lookup_database,
            "lookupMethod": self.lookup_method,
            "lookupSearch": self.lookup_terms,
            "lookupConfidence": self.lookup_confidence,
            "lookupType": self.reference_type,
        }


def extracted_payload(items: Iterable[CitationItem]) -> dict[str, dict[str, Any]]:
    """The whole extraction, keyed by citation id."""
    return {item.id: item.to_extracted_dict() for item in items}


def lookup_payload(items: Iterable[CitationItem]) -> dict[str, dict[str, Any]]:
    """The whole lookup result, keyed by citation id."""
    return {item.id: item.to_lookup_dict() for item in items}
