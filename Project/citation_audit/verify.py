"""Function two: one citation in, the same citation checked and corrected out.

Where `extract.extract_citations_to_json` copies what the PDF says, this module does
the opposite: it takes one citation, looks it up in Crossref (with an optional OpenAlex
pass) and OpenLibrary, and reports what the authoritative record says. The printed
fields are kept and the corrections are placed in `correctAuthors` and `correctYear`;
the title and source are brought up to the verified values, and `rawText` becomes a
short note of what was checked and what changed.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import config
from .books import OpenLibraryResolver
from .config import Settings
from .extract import write_json
from .models import CitationItem, RawCitation, Resolution
from .resolve import (
    CrossrefResolver,
    looks_like_book,
    normalize_doi,
    normalize_isbn,
    normalize_text,
)

# An author list written as prose: "Acuña, Gómez, Juristo", "Smith and Jones",
# "Smith & Jones". Split on the separators reference lists actually use.
_AUTHOR_SPLIT = re.compile(r"\s*(?:,|;|\band\b|&)\s*", re.IGNORECASE)
_YEAR_PATTERN = re.compile(r"(1[5-9]\d\d|20\d\d|21\d\d)")


def _clean(value: str) -> str:
    """Collapse whitespace so a note stays on one readable line."""
    return " ".join((value or "").split())


def split_authors(value: str) -> list[str]:
    """Split an author string into individual names."""
    parts = [part.strip() for part in _AUTHOR_SPLIT.split(value or "") if part.strip()]
    return parts


def parse_year(value: str) -> int | None:
    """Pull a four-digit publication year out of a field, or return None."""
    match = _YEAR_PATTERN.search(value or "")
    return int(match.group(1)) if match else None


def citation_to_raw(item: CitationItem) -> RawCitation:
    """Convert an interchange citation into the internal extraction model.

    The venue travels with the citation, so the resolver can use it; everything else
    the resolver needs is in the entry text, where the printed ISBN, DOI and title
    are all still present.
    """
    source = item.source.strip()
    doi = normalize_doi(source) or normalize_doi(item.raw_text)
    return RawCitation(
        title=item.name.strip(),
        authors=split_authors(item.authors),
        year=parse_year(item.year),
        venue=item.venue.strip(),
        doi=doi,
        url=source if source.lower().startswith(("http://", "https://")) else "",
        raw_reference_text=item.raw_text.strip(),
    )


def resolve_one(
    citation: RawCitation,
    link_resolver: CrossrefResolver,
    book_resolver: OpenLibraryResolver | None,
) -> Resolution:
    """Resolve one citation, trying the right source first.

    Books go to OpenLibrary before Crossref. A Crossref search for a book title
    returns journal articles and chapters about the book, and those match on title
    and year closely enough to look like a verified hit. Asking Crossref first
    therefore produces confidently wrong links for exactly the references that need
    the most care.

    When OpenLibrary has nothing, OpenAlex gets the next turn: it indexes books and
    chapters that Crossref misses, and its record still has to clear the same strict
    matching rules. Only a confident Crossref record is allowed after that; the
    forgiving second pass always returns *something* for a book title, and that
    something is usually an article about the book.
    """
    if book_resolver is not None and looks_like_book(citation):
        resolution = book_resolver.resolve(citation)
        if resolution.linked:
            return resolution
        openalex = link_resolver.resolve_openalex(citation)
        if openalex.linked:
            return openalex
        # The catalogue had nothing usable. A book chapter or an edition with its own
        # DOI can still be the right record, so Crossref gets a turn, but only a
        # confident one. Its forgiving second pass will always return *something* for
        # a book title, and that something is usually an article about the book or a
        # lecture-notes chapter covering it, which a reader has no reason to doubt.
        article = link_resolver.resolve(citation)
        if article.linked and "relaxed" not in article.resolved_via:
            return article
        return resolution

    return link_resolver.resolve(citation)


def make_resolvers(
    cfg: Settings,
) -> tuple[CrossrefResolver, OpenLibraryResolver | None]:
    """Build the article and book resolvers described by the settings."""
    link_resolver = CrossrefResolver(
        mailto=cfg.mailto,
        openalex_api_key=cfg.openalex_key,
        threshold=cfg.match_threshold,
    )
    book_resolver = OpenLibraryResolver() if cfg.books_enabled else None
    return link_resolver, book_resolver


def _resolved_source(resolution: Resolution) -> str:
    """The best link the record offers, preferring a DOI over a landing page."""
    return resolution.doi_url or resolution.landing_url or resolution.oa_pdf_url


def _fallback_source(source: str) -> str:
    """Keep a printed source when the lookup found nothing, as a usable link."""
    text = source.strip()
    if not text:
        return ""
    doi = normalize_doi(text)
    if doi and not text.lower().startswith("http"):
        return f"https://doi.org/{doi}"
    return text


def _verified_authors(resolution: Resolution) -> str:
    return ", ".join(a.strip() for a in resolution.record_authors if a.strip())


def _corrections(item: CitationItem, resolution: Resolution) -> list[str]:
    """Describe, in plain words, every field the record disagrees with."""
    if not resolution.linked:
        return []
    changes: list[str] = []

    if resolution.record_title and normalize_text(resolution.record_title) != normalize_text(
        item.name
    ):
        changes.append(f'title corrected to "{_clean(resolution.record_title)}"')

    verified_authors = _verified_authors(resolution)
    if verified_authors and normalize_text(verified_authors) != normalize_text(item.authors):
        changes.append(f"authors corrected to {verified_authors}")

    if resolution.record_year and parse_year(item.year) != resolution.record_year:
        changes.append(
            f"year corrected from {item.year or 'unknown'} to {resolution.record_year}"
        )

    resolved = _resolved_source(resolution)
    if resolved and resolved.strip() != item.source.strip():
        if item.source.strip():
            changes.append(f"source corrected to {resolved}")
        else:
            changes.append(f"source filled in as {resolved}")
    return changes


def _notes(item: CitationItem, resolution: Resolution) -> str:
    """The audit note that replaces `rawText` in function two's output."""
    if resolution.linked:
        status = "GUESS (not verified)" if resolution.is_guess else "Verified"
        parts = [
            (
                f"{status} via {resolution.resolved_via or 'lookup'} "
                f"(confidence {resolution.confidence:.2f})."
            )
        ]
    else:
        parts = ["Unresolved: no matching record was found."]

    corrections = _corrections(item, resolution)
    if corrections:
        parts.append("Corrections: " + "; ".join(corrections) + ".")

    note = _clean(resolution.note)
    if note:
        parts.append(note)
    return " ".join(parts)


def _infer_reference_type(item: CitationItem) -> str:
    """Name the kind of work from the printed entry when no record matched.

    The five lookup fields are function two's report, and an entry with no link still
    has a kind: a printed ISBN or a publisher in the venue is a book, a printed DOI is
    an article, and a bare URL is a webpage.
    """
    raw = citation_to_raw(item)
    if normalize_isbn(item.raw_text) or normalize_isbn(item.source):
        return "book"
    if raw.doi:
        return "article"
    if item.source.strip().lower().startswith(("http://", "https://")):
        return "webpage"
    if looks_like_book(raw):
        return "book"
    return "unknown"


def apply_resolution(item: CitationItem, resolution: Resolution) -> CitationItem:
    """Fold a resolution back into the interchange format.

    The printed fields are preserved; the differences live in the correction fields
    and in the notes. A verified title replaces the printed one because there is no
    `correctName` slot, and a printed source is kept when the lookup found nothing.

    The five lookup fields say where the accepted record came from. An entry with no
    catalogue match reports a printed link, when the PDF gave one, as `Printed`; the
    confidence stays null because nothing was verified.
    """
    matched_source = _resolved_source(resolution)
    fallback_source = "" if matched_source else _fallback_source(item.source)
    source = matched_source or fallback_source

    if resolution.linked:
        database = resolution.database or None
        method = resolution.method or None
        terms = resolution.terms or None
        confidence = round(resolution.confidence, 4)
    elif fallback_source:
        database = "Printed"
        method = "doi" if normalize_doi(item.source) else "url"
        terms = item.source.strip()
        confidence = None
    else:
        database = None
        method = None
        terms = None
        confidence = None

    verified_authors = _verified_authors(resolution)
    return CitationItem(
        id=item.id,
        name=_clean(resolution.record_title) or item.name,
        authors=item.authors,
        correct_authors=verified_authors or None,
        year=item.year,
        correct_year=str(resolution.record_year) if resolution.record_year else None,
        venue=item.venue,
        source=source,
        found_source=bool(source),
        raw_text=_notes(item, resolution),
        lookup_database=database,
        lookup_method=method,
        lookup_terms=terms,
        lookup_confidence=confidence,
        reference_type=resolution.reference_type or _infer_reference_type(item),
    )


def _as_item(citation: CitationItem | dict[str, Any] | str) -> CitationItem:
    if isinstance(citation, CitationItem):
        return citation
    if isinstance(citation, str):
        return CitationItem.model_validate_json(citation)
    if isinstance(citation, dict):
        return CitationItem.model_validate(citation)
    raise TypeError(
        "citation must be a CitationItem, a dict, or a JSON string, not "
        f"{type(citation).__name__}"
    )


def resolve_single_citation(
    citation: CitationItem | dict[str, Any] | str,
    *,
    settings: Settings | None = None,
    output_path: str | Path | None = None,
    link_resolver: CrossrefResolver | None = None,
    book_resolver: OpenLibraryResolver | None = None,
    progress: bool = False,
) -> dict[str, Any]:
    """Check one citation against Crossref and OpenLibrary and return it corrected.

    The result keeps the same shape as function one's output: `name` and `source`
    hold the verified values, `correctAuthors` and `correctYear` hold the record's
    own values when a record was found, and `rawText` becomes a note explaining what
    was verified and what changed.

    Args:
        citation: One citation as a `CitationItem`, a dict, or a JSON string.
        settings: Pre-loaded configuration, normally left unset.
        output_path: Write the single corrected citation here as JSON, if given.
        link_resolver: Reuse an existing Crossref resolver. Passing one across a
            batch shares its cache and its request throttle, which is faster and
            kinder to the APIs than building a new resolver per citation.
        book_resolver: Reuse an existing OpenLibrary resolver, as above.
        progress: Print one line before the lookup.

    Returns:
        The corrected citation as a dict with camelCase keys.
    """
    cfg = settings or config.load()
    if link_resolver is None or (book_resolver is None and cfg.books_enabled):
        default_link, default_book = make_resolvers(cfg)
        link_resolver = link_resolver or default_link
        book_resolver = book_resolver or default_book

    item = _as_item(citation)
    raw = citation_to_raw(item)
    if progress:
        print(f"  resolving {item.id or '?'}: {_clean(item.name) or '(untitled)'}")

    try:
        resolution = resolve_one(raw, link_resolver, book_resolver)
    except Exception as exc:  # one bad lookup must not lose the other citations
        resolution = Resolution(note=f"Lookup failed: {exc}")

    result = apply_resolution(item, resolution)
    if output_path is not None:
        write_json(output_path, result.to_dict(lookup=True))
    return result.to_dict(lookup=True)


__all__ = [
    "apply_resolution",
    "citation_to_raw",
    "make_resolvers",
    "parse_year",
    "resolve_one",
    "resolve_single_citation",
    "split_authors",
]
