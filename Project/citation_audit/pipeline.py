"""The orchestration function: PDF in, cited-paper report out."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import config
from .books import OpenLibraryResolver
from .config import ModelTarget, Settings
from .errors import ModelRequestError, OutputError
from .model_router import ModelRouter
from .models import CitationList, RawCitation, Resolution, ResolvedCitation
from .pdf_text import chunk_pages, estimate_tokens, extract_pages, render_pages
from .report import render_report
from .resolve import (
    CrossrefResolver,
    citation_key,
    looks_like_book,
    normalize_text,
)

logger = logging.getLogger(__name__)

DEFAULT_CITATION_PROMPT = """\
Find every bibliographic reference cited in this document.

For each reference, report:
- the number the reference list gives it, copied exactly as printed, such as 12 or
  [12]; leave it empty if the list is not numbered
- the title of the cited work
- the author surnames, in citation order
- the publication year
- the journal, conference or publisher
- the DOI, but only if a DOI is literally printed in the text
- the reference entry copied verbatim
- the page numbers where the reference appears

Keep each reference's own printed number. Do not renumber the list, and do not
invent a number for an entry that has none.

Extract the reference list and the in-text citation markers. Do not follow or resolve
any link, and do not guess a DOI that is not printed in the text.
"""

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TEXT_FIELDS = ("title", "venue", "raw_reference_text")


def _strip_control_chars(value: str) -> str:
    """Drop control characters that cannot occur in real bibliographic text."""
    return _CONTROL_CHARS.sub("", value)


def _repair_citation(citation: RawCitation) -> int:
    """Strip damaged characters from every text field, returning how many were dropped.

    The OpenAI-compatible endpoint intermittently returns a NUL where an accented
    character belongs, so the character is lost before we ever see it. Removing it
    keeps the report readable instead of printing a NUL glyph.
    """
    dropped = 0
    for field in _TEXT_FIELDS:
        value = getattr(citation, field, "") or ""
        fixed = _strip_control_chars(value)
        if fixed != value:
            dropped += len(value) - len(fixed)
            setattr(citation, field, fixed)
    if citation.authors:
        authors: list[str] = []
        for author in citation.authors:
            fixed = _strip_control_chars(author)
            dropped += len(author) - len(fixed)
            authors.append(fixed)
        citation.authors = authors
    return dropped


def merge_citations(groups: list[list[RawCitation]]) -> list[RawCitation]:
    """Merge citations from several chunks, folding duplicates into one entry."""
    merged: dict[str, RawCitation] = {}
    order: list[str] = []
    for group in groups:
        for citation in group:
            key = citation_key(citation)
            existing = merged.get(key)
            if existing is None:
                merged[key] = citation.model_copy(deep=True)
                order.append(key)
                continue
            existing.raw_reference_text = (
                existing.raw_reference_text or citation.raw_reference_text
            )
            existing.title = existing.title or citation.title
            existing.venue = existing.venue or citation.venue
            existing.doi = existing.doi or citation.doi
            existing.reference_number = (
                existing.reference_number or citation.reference_number
            )
            if existing.year is None:
                existing.year = citation.year
            for name in citation.authors:
                if name not in existing.authors:
                    existing.authors.append(name)
            existing.cited_on_pages = sorted(
                set(existing.cited_on_pages) | set(citation.cited_on_pages)
            )
    return [merged[key] for key in order]


def default_output_path(pdf_path: str | Path) -> Path:
    path = Path(pdf_path).expanduser()
    return path.with_name(f"{path.stem}_citations.txt")


def _resolve_one(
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
    """
    if book_resolver is not None and looks_like_book(citation):
        resolution = book_resolver.resolve(citation)
        if resolution.linked:
            return resolution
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


def _flag_shared_dois(resolved: list[ResolvedCitation]) -> None:
    """Catch two different references that resolved to the same DOI.

    Only one of them can be right. This happens when a reference list cites both a
    conference paper and a journal version of the same work: the titles differ by a
    word, so the weaker match takes the stronger match's DOI and is reported at
    full confidence. The lower-scoring one is marked as a guess and told which
    reference it collided with, so a wrong link is never presented as verified.
    """
    by_doi: dict[str, list[ResolvedCitation]] = {}
    for item in resolved:
        doi = item.resolution.doi
        if doi and not item.resolution.is_guess:
            by_doi.setdefault(doi, []).append(item)

    for doi, group in by_doi.items():
        if len(group) < 2:
            continue
        # A reference list that lists the same work twice is legitimate, so titles are
        # compared exactly rather than by similarity. A journal paper and its
        # conference version differ by a single word, and that is exactly the pair
        # that must be caught, so erring towards flagging is the safe direction: the
        # alternative is a wrong link presented as verified.
        same_work = len({normalize_text(item.raw.title) for item in group}) == 1
        if same_work:
            continue
        keeper = max(group, key=lambda item: item.resolution.confidence)
        for item in group:
            if item is keeper:
                continue
            item.resolution.is_guess = True
            item.resolution.note = (
                f"Another reference in this document, [{keeper.label}], also resolves to "
                f"DOI {doi}. Two different works cannot share one DOI, so this link is "
                "probably the wrong one and is shown as a guess. Check the title, "
                "authors and year before relying on it."
            )


def audit_pdf(
    pdf_path: str | Path,
    prompt: str | None = None,
    api_key: str | None = None,
    *,
    settings: Settings | None = None,
    model: str | None = None,
    base_url: str | None = None,
    output_path: str | Path | None = None,
    max_pages: int | None = None,
    progress: bool = False,
    debug: bool = False,
) -> Path:
    """Extract citations from a PDF, resolve their links, and write a text report.

    Settings not passed in are read from config.toml.

    Args:
        pdf_path: Relative or absolute path to the PDF to audit.
        prompt: Instruction sent to the model with the document text. Defaults to
            [prompt] task in config.toml.
        api_key: Model provider key. Defaults to [model] key in config.toml.
        settings: Pre-loaded configuration, for callers that want to reuse one parsed
            config across several calls. Normally left unset.
        model: Model identifier. Replaces the configured model order entirely, so only
            this single model is used.
        base_url: Override for the provider's OpenAI-compatible endpoint.
        output_path: Where to write the report. Defaults to [output] path in
            config.toml, and failing that to the PDF's own directory.
        max_pages: Only read this many pages from the start of the document.
        progress: Print progress to stdout.
        debug: Print the model priority order, which model answered each chunk, and
            every model switch with the reason for it.

    Returns:
        The path to the written report.
    """
    cfg = settings or config.load()

    def log(message: str) -> None:
        if progress:
            print(message)

    def trace(message: str) -> None:
        if debug:
            print(message)

    if model:
        chosen = (ModelTarget("override", base_url or "", api_key or cfg.key, model),)
    else:
        chosen = cfg.targets
    router = ModelRouter(chosen)

    instruction = (prompt or cfg.task_prompt or DEFAULT_CITATION_PROMPT).strip()

    pages = extract_pages(pdf_path)
    total_pages = len(pages)
    if max_pages is not None and max_pages > 0:
        pages = pages[:max_pages]
    empty_pages = sum(1 for page in pages if not page.text.strip())
    if not any(page.text.strip() for page in pages):
        raise ModelRequestError(
            "No text could be read from this PDF. It is most likely a scan, so run OCR on it "
            "first, then run the audit again."
        )

    groups = chunk_pages(pages, cfg.token_budget)
    log(f"Read {len(pages)} page(s); sending {len(groups)} request(s) to {router.label}.")
    trace(f"  model priority order: {router.describe_plan()}")

    batches: list[list[RawCitation]] = []
    switched = 0
    for position, group in enumerate(groups, start=1):
        span = f"pages {group[0].number}-{group[-1].number}"
        log(f"  [{position}/{len(groups)}] extracting citations from {span}...")
        trace(f"  [{position}/{len(groups)}] asking {router.label}")
        document = render_pages(group)
        user = f"{instruction}\n\n--- DOCUMENT ---\n{document}\n--- END DOCUMENT ---"
        result = router.complete(cfg.system_prompt, user, CitationList)
        for switch in router.switches[switched:]:
            trace(f"  !! model switch: {switch.from_label} -> {switch.to_label}")
            trace(f"     reason: {switch.reason}")
        switched = len(router.switches)
        found = [c for c in result.citations if _has_content(c)]
        batches.append(found)
        log(f"      found {len(found)} reference(s)")

    citations = merge_citations(batches)

    dropped = sum(_repair_citation(citation) for citation in citations)
    if dropped:
        log(f"      dropped {dropped} damaged character(s) the model returned as NUL.")

    if not citations:
        log("No references were found in the extracted text.")

    link_resolver = CrossrefResolver(
        mailto=cfg.mailto,
        openalex_api_key=cfg.openalex_key,
        threshold=cfg.match_threshold,
    )
    book_resolver = OpenLibraryResolver() if cfg.books_enabled else None

    resolved: list[ResolvedCitation] = []
    for position, citation in enumerate(citations, start=1):
        log(f"  resolving {position}/{len(citations)}: {_brief(citation)}")
        try:
            resolution = _resolve_one(citation, link_resolver, book_resolver)
        except Exception as exc:
            logger.warning("Resolution failed for %r: %s", citation.title, exc)
            resolution = _failed_resolution(str(exc))
        resolved.append(
            ResolvedCitation(index=position, raw=citation, resolution=resolution)
        )

    _flag_shared_dois(resolved)

    if router.switched:
        log(f"Note: the model changed during this run ({len(router.switches)} switch(es)).")
    trace(f"  models used: {' -> '.join(router.models_used)}")

    text = render_report(
        resolved,
        source_pdf=str(pdf_path),
        model=router.models_used[0],
        page_count=total_pages,
        pages_processed=len(pages),
        chunk_count=len(groups),
        empty_pages=empty_pages,
        generated_at=datetime.now(UTC),
        model_plan=router.describe_plan(),
        models_used=router.models_used,
        model_switches=router.switches,
    )

    # An explicit argument wins, then [output] path in config.toml, then the
    # report sits next to the PDF it describes.
    requested = output_path or cfg.output_path
    target = Path(requested).expanduser() if requested else default_output_path(pdf_path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    except OSError as exc:
        raise OutputError(f"Could not write the report to {target}: {exc}") from exc

    log(f"Wrote {target}")
    return target


def _has_content(citation: RawCitation) -> bool:
    return bool(
        citation.title.strip()
        or citation.raw_reference_text.strip()
        or citation.doi.strip()
        or citation.authors
    )


def _brief(citation: RawCitation) -> str:
    title = " ".join(citation.title.split())
    if not title:
        title = " ".join(citation.raw_reference_text.split())[:50]
    return title or "(untitled)"


def _failed_resolution(reason: str) -> Any:
    from .models import Resolution

    return Resolution(note=f"Lookup failed: {reason}")


__all__ = [
    "DEFAULT_CITATION_PROMPT",
    "audit_pdf",
    "default_output_path",
    "estimate_tokens",
    "merge_citations",
]
