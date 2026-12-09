"""Schemas for extracted citations and for their resolved links."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

# The fields function two adds to the interchange object. Kept in one place so the
# raw writer and the resolved writer cannot drift apart.
_LOOKUP_KEYS = (
    "lookupDatabase",
    "lookupMethod",
    "lookupTerms",
    "lookupConfidence",
    "referenceType",
)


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
    # is. Function two copies these into the five flat lookup fields, so the resolver
    # that actually made the call decides them and the note writer only reports them.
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

    The field names are camelCase on the wire and snake_case in Python. Function one
    fills the fields from the PDF and leaves both correction fields null; function
    two fills them from the verified catalogue record. `raw_text` carries the entry
    verbatim from function one, and the audit notes from function two. `venue` is
    printed data like the rest and travels through unchanged; the resolver reads it
    to tell a conference paper from its journal version and to spot books.

    The five lookup fields are filled only by function two. `to_dict()` leaves them
    out unless `lookup=True`, so function one's file keeps the original ten-field
    contract while function two's file says how each record was found.
    """

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    id: str = ""
    name: str = ""
    authors: str = ""
    correct_authors: str | None = Field(default=None, alias="correctAuthors")
    year: str = ""
    correct_year: str | None = Field(default=None, alias="correctYear")
    venue: str = ""
    source: str = ""
    found_source: bool = Field(default=False, alias="foundSource")
    raw_text: str = Field(default="", alias="rawText")
    lookup_database: str | None = Field(default=None, alias="lookupDatabase")
    lookup_method: str | None = Field(default=None, alias="lookupMethod")
    lookup_terms: str | None = Field(default=None, alias="lookupTerms")
    lookup_confidence: float | None = Field(default=None, alias="lookupConfidence")
    reference_type: str | None = Field(default=None, alias="referenceType")

    def to_dict(self, *, lookup: bool = False) -> dict[str, Any]:
        """The object as it is written to JSON, with the camelCase keys.

        The lookup fields are omitted by default so function one's output stays the
        ten-field contract. Function two passes `lookup=True` to add them.
        """
        data = self.model_dump(by_alias=True)
        if not lookup:
            for key in _LOOKUP_KEYS:
                data.pop(key, None)
        return data
