"""Schemas for extracted citations and for their resolved links."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class RawCitation(BaseModel):
    """One reference as read out of the PDF by the model."""

    model_config = ConfigDict(extra="ignore")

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
    raw_reference_text: str = Field(
        default="",
        description="The reference entry copied verbatim from the PDF.",
    )
    cited_on_pages: list[int] = Field(
        default_factory=list,
        description="1-based page numbers where this reference appears.",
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
    confidence: float = 0.0
    matched_fields: list[str] = Field(default_factory=list)
    resolved_via: str = ""
    note: str = ""
    is_guess: bool = False

    @property
    def linked(self) -> bool:
        return bool(self.doi or self.oa_pdf_url)


class ResolvedCitation(BaseModel):
    """A citation paired with its resolution, ready for rendering."""

    index: int
    raw: RawCitation
    resolution: Resolution

    @property
    def verified(self) -> bool:
        return bool(self.resolution.doi or self.resolution.oa_pdf_url)