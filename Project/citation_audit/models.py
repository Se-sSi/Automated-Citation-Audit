"""Schemas for extracted citations and for their resolved links."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Punctuation that sits around a reference number in a printed list, such as
# "[12]", "12." or "[3]:", rather than being part of the number itself.
_NUMBER_DECORATION = "[](){}.,;:"


class RawCitation(BaseModel):
    """One reference as read out of the PDF by the model."""

    model_config = ConfigDict(extra="ignore")

    reference_number: str = Field(
        default="",
        description=(
            "The reference's own number exactly as printed in the list, for example"
            " '12' or '[12]'. Empty string if the list is unnumbered."
        ),
    )
    title: str = Field(
        default="",
        description="Title of the cited work. Empty string if no title could be read.",
    )
    authors: list[str] = Field(
        default_factory=list,
        description="Author surnames in citation order, best effort.",
    )
    year: int | None = Field(
        default=None,
        description="Publication year, or null if absent or unparseable.",
    )
    venue: str = Field(
        default="",
        description="Journal, conference or publisher name. Empty string if unknown.",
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
        description="The reference entry copied verbatim from the PDF.",
    )
    cited_on_pages: list[int] = Field(
        default_factory=list,
        description="1-based page numbers where this reference appears.",
    )

    @field_validator("reference_number")
    @classmethod
    def _clean_reference_number(cls, value: str) -> str:
        """Reduce '[12]', '12.', '[3]:' and ' 12 ' to one consistent label: '12'.

        The model copies the number as it appears in the PDF, so brackets and
        trailing punctuation are decoration around the number rather than part of
        it. Both ends are stripped until only the number is left. A value too long
        to be a label is a sentence that was misread as a number, so it is dropped
        and the positional fallback is used instead.
        """
        text = (value or "").strip()
        while text and text[0] in _NUMBER_DECORATION:
            text = text[1:].strip()
        while text and text[-1] in _NUMBER_DECORATION:
            text = text[:-1].strip()
        return text if len(text) <= 12 else ""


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
    verbatim from function one, and the audit notes from function two.
    """

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    id: str = ""
    name: str = ""
    authors: str = ""
    correct_authors: str | None = Field(default=None, alias="correctAuthors")
    year: str = ""
    correct_year: str | None = Field(default=None, alias="correctYear")
    source: str = ""
    found_source: bool = Field(default=False, alias="foundSource")
    raw_text: str = Field(default="", alias="rawText")

    def to_dict(self) -> dict[str, Any]:
        """The object as it is written to JSON, with the camelCase keys."""
        return self.model_dump(by_alias=True)


class ResolvedCitation(BaseModel):
    """A citation paired with its resolution, ready for rendering."""

    index: int
    raw: RawCitation
    resolution: Resolution

    @property
    def verified(self) -> bool:
        return bool(self.resolution.doi or self.resolution.oa_pdf_url or self.resolution.isbn)

    @property
    def label(self) -> str:
        """How the reference is numbered in the report.

        Use the number printed in the PDF, so a reader can find the entry in the
        document's own reference list. Position in the report is a fallback for
        references with no readable printed number.
        """
        return self.raw.reference_number or str(self.index)
