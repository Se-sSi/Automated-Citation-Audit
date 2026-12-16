"""Function two: one citation in, what the catalogue says about it out.

Where `extract.extract_citations_to_json` copies what the PDF says, this module does
the opposite: it takes one citation, looks it up in Crossref (with an optional OpenAlex
pass) and OpenLibrary, and reports what the authoritative record says. The result is
the catalogue view written to lookup.json: its fields come from the matched record,
and an entry that matched nothing leaves them blank. `lookupInfo` says what was
checked and what changed relative to the printed entry.
"""

from __future__ import annotations

import json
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
    """The audit note carried in `lookupInfo`."""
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


def apply_resolution(item: CitationItem, resolution: Resolution) -> CitationItem:
    """Fold a resolution into the catalogue view written to lookup.json.

    The lookup view holds only what the record says. When no record matched, every
    record field is blank: the printed values are already in extracted.json, and a
    lookup that found nothing must not present the printed text as a found result.
    The note still compares the record with the printed entry, so a correction is
    visible in `lookupInfo`.
    """
    if resolution.linked:
        name = _clean(resolution.record_title)
        authors = _verified_authors(resolution)
        year = str(resolution.record_year) if resolution.record_year else ""
        venue = _clean(resolution.record_venue)
        source = _resolved_source(resolution)
        database = resolution.database or ""
        method = resolution.method or ""
        terms = resolution.terms or ""
        confidence = round(resolution.confidence, 4)
        reference_type = resolution.reference_type or ""
    else:
        name = authors = year = venue = source = ""
        database = method = terms = ""
        confidence = None
        reference_type = ""

    return CitationItem(
        id=item.id,
        name=name,
        authors=authors,
        year=year,
        venue=venue,
        source=source,
        raw_text=_notes(item, resolution),
        lookup_database=database,
        lookup_method=method,
        lookup_terms=terms,
        lookup_confidence=confidence,
        reference_type=reference_type,
    )


_INPUT_KEYS = {
    "extractedName": "name",
    "extractedAuthors": "authors",
    "extractedYear": "year",
    "extractedVenue": "venue",
    "extractedSource": "source",
    "extractedRawText": "raw_text",
    "rawText": "raw_text",
}


def _as_item(citation: CitationItem | dict[str, Any] | str) -> CitationItem:
    if isinstance(citation, CitationItem):
        return citation
    if isinstance(citation, str):
        data = json.loads(citation)
    elif isinstance(citation, dict):
        data = citation
    else:
        raise TypeError(
            "citation must be a CitationItem, a dict, or a JSON string, not "
            f"{type(citation).__name__}"
        )
    return CitationItem.model_validate(
        {_INPUT_KEYS.get(key, key): value for key, value in data.items()}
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
    """Check one citation against Crossref and OpenLibrary and return its lookup view.

    The result is a one-key object `{id: {...}}`, the same shape as one entry of
    lookup.json. The value holds only what the catalogue record says; when no record
    matched, every record field is blank and `lookupInfo` explains why. The printed
    values are not repeated here, because they are already in extracted.json.

    Args:
        citation: One citation as a `CitationItem`, a dict, or a JSON string. A dict
            may use the `extracted*` keys from extracted.json, the old printed keys,
            or the `CitationItem` field names.
        settings: Pre-loaded configuration, normally left unset.
        output_path: Write the single lookup entry here as JSON, if given.
        link_resolver: Reuse an existing Crossref resolver. Passing one across a
            batch shares its cache and its request throttle, which is faster and
            kinder to the APIs than building a new resolver per citation.
        book_resolver: Reuse an existing OpenLibrary resolver, as above.
        progress: Print one line before the lookup.

    Returns:
        A one-key object keyed by the citation id, holding the lookup entry.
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
    entry = {result.id: result.to_lookup_dict()}
    if output_path is not None:
        write_json(output_path, entry)
    return entry


__all__ = [
    "apply_resolution",
    "citation_to_raw",
    "make_resolvers",
    "parse_year",
    "resolve_one",
    "resolve_single_citation",
    "split_authors",
]
