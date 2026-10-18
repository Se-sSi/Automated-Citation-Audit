"""The all-in-one orchestration: PDF in, cited-paper report out.

This predates the two-function split. It is kept so the text report keeps working,
and it now shares its extraction and lookup code with the two public functions rather
than carrying its own copies. New code should call
`extract.extract_citations_to_json` and `verify.resolve_single_citation` instead.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

from . import config
from .config import Settings
from .errors import OutputError
from .extract import (
    DEFAULT_CITATION_PROMPT,
    extract_raw_citations,
    merge_citations,
)
from .model_router import make_router
from .models import RawCitation, Resolution, ResolvedCitation
from .pdf_text import estimate_tokens
from .report import render_report
from .resolve import normalize_text
from .verify import make_resolvers, resolve_one

logger = logging.getLogger(__name__)


def default_output_path(pdf_path: str | Path) -> Path:
    path = Path(pdf_path).expanduser()
    return path.with_name(f"{path.stem}_citations.txt")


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
        api_key: Model provider key. Defaults to the configured key.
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

    router = make_router(cfg, model=model, base_url=base_url, api_key=api_key)
    instruction = (prompt or cfg.task_prompt or DEFAULT_CITATION_PROMPT).strip()

    trace(f"  model priority order: {router.describe_plan()}")
    extraction = extract_raw_citations(
        pdf_path,
        cfg,
        router,
        instruction,
        max_pages=max_pages,
        reference_only=False,
        log=log,
        trace=trace,
    )
    log(
        f"Read {len(extraction.pages)} page(s); sending {extraction.chunk_count} "
        f"request(s) to {router.label}."
    )
    citations = extraction.citations
    if not citations:
        log("No references were found in the extracted text.")

    link_resolver, book_resolver = make_resolvers(cfg)
    resolved: list[ResolvedCitation] = []
    for position, citation in enumerate(citations, start=1):
        log(f"  resolving {position}/{len(citations)}: {_brief(citation)}")
        try:
            resolution = resolve_one(citation, link_resolver, book_resolver)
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
        page_count=extraction.total_pages,
        pages_processed=len(extraction.pages),
        chunk_count=extraction.chunk_count,
        empty_pages=extraction.empty_pages,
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


def _brief(citation: RawCitation) -> str:
    title = " ".join(citation.title.split())
    if not title:
        title = " ".join(citation.raw_reference_text.split())[:50]
    return title or "(untitled)"


def _failed_resolution(reason: str) -> Resolution:
    return Resolution(note=f"Lookup failed: {reason}")


__all__ = [
    "DEFAULT_CITATION_PROMPT",
    "audit_pdf",
    "default_output_path",
    "estimate_tokens",
    "merge_citations",
]
