"""The orchestration function: PDF in, cited-paper report out."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import config
from .errors import ModelRequestError, OutputError
from .llm_client import SYSTEM_PROMPT, ChatBackend, OpenAIChatBackend
from .models import CitationList, RawCitation, ResolvedCitation
from .pdf_text import chunk_pages, estimate_tokens, extract_pages, render_pages
from .report import render_report
from .resolve import CrossrefResolver, LinkResolver, citation_key

logger = logging.getLogger(__name__)

DEFAULT_CITATION_PROMPT = """\
Find every bibliographic reference cited in this document.

For each reference, report:
- the title of the cited work
- the author surnames, in citation order
- the publication year
- the journal, conference or publisher
- the DOI, but only if a DOI is literally printed in the text
- the reference entry copied verbatim
- the page numbers where the reference appears

Extract the reference list and the in-text citation markers. Do not follow or resolve
any link, and do not guess a DOI that is not printed in the text.
"""

SYSTEM_INSTRUCTION = (
    f"{SYSTEM_PROMPT}\n\n"
    "Resolve in-text citation markers such as [3] or (Smith et al., 2020) to their full "
    "entries in the reference list, so each work is reported once with complete metadata."
)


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


def audit_pdf(
    pdf_path: str | Path,
    prompt: str,
    api_key: str,
    *,
    model: str | None = None,
    base_url: str | None = None,
    output_path: str | Path | None = None,
    max_pages: int | None = None,
    mailto: str | None = None,
    openalex_api_key: str | None = None,
    token_budget: int | None = None,
    match_threshold: float | None = None,
    provider: Any = None,
    chat: ChatBackend | None = None,
    resolver: LinkResolver | None = None,
    progress: bool = False,
) -> Path:
    """Extract citations from a PDF, resolve their links, and write a text report.

    Args:
        pdf_path: Relative or absolute path to the PDF to audit.
        prompt: Instruction sent to the model together with the document text.
        api_key: API key for the model provider.
        model: Model identifier. Defaults to the configured default model.
        base_url: Override for OpenAI-compatible endpoints.
        output_path: Where to write the report. Defaults to the PDF's directory.
        max_pages: Only read this many pages from the start of the document.
        mailto: Contact email, which unlocks the Crossref polite pool.
        openalex_api_key: Optional. Enables open-access PDF lookups via OpenAlex.
        token_budget: Maximum tokens per model request. Defaults to the configured budget.
        match_threshold: Confidence required to call a link verified.
        provider: Optional SDK provider factory, for non-OpenAI routes such as Bedrock.
        chat: Pre-built model client. Supply one to bypass the network entirely.
        resolver: Pre-built link resolver. Supply one to bypass the network entirely.
        progress: Print progress to stdout.

    Returns:
        The path to the written report.
    """
    chosen_model = model or config.default_model()
    budget = token_budget if token_budget is not None else config.token_budget()
    threshold = match_threshold if match_threshold is not None else config.match_threshold()
    instruction = prompt.strip() if prompt and prompt.strip() else DEFAULT_CITATION_PROMPT

    def log(message: str) -> None:
        if progress:
            print(message)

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

    groups = chunk_pages(pages, budget)
    log(f"Read {len(pages)} page(s); sending {len(groups)} request(s) to {chosen_model}.")

    backend = chat or OpenAIChatBackend(
        api_key,
        chosen_model,
        base_url=base_url if base_url is not None else config.base_url(),
        provider=provider,
    )

    batches: list[list[RawCitation]] = []
    for position, group in enumerate(groups, start=1):
        span = f"pages {group[0].number}-{group[-1].number}"
        log(f"  [{position}/{len(groups)}] extracting citations from {span}...")
        document = render_pages(group)
        user = f"{instruction}\n\n--- DOCUMENT ---\n{document}\n--- END DOCUMENT ---"
        result = backend.complete(SYSTEM_INSTRUCTION, user, CitationList)
        found = [c for c in result.citations if _has_content(c)]
        batches.append(found)
        log(f"      found {len(found)} reference(s)")

    citations = merge_citations(batches)
    if not citations:
        log("No references were found in the extracted text.")

    link_resolver = resolver or CrossrefResolver(
        mailto=mailto if mailto is not None else config.mailto(),
        openalex_api_key=(
            openalex_api_key
            if openalex_api_key is not None
            else config.openalex_api_key()
        ),
        threshold=threshold,
    )

    resolved: list[ResolvedCitation] = []
    for position, citation in enumerate(citations, start=1):
        log(f"  resolving {position}/{len(citations)}: {_brief(citation)}")
        try:
            resolution = link_resolver.resolve(citation)
        except Exception as exc:
            logger.warning("Resolution failed for %r: %s", citation.title, exc)
            resolution = _failed_resolution(str(exc))
        resolved.append(
            ResolvedCitation(index=position, raw=citation, resolution=resolution)
        )

    text = render_report(
        resolved,
        source_pdf=str(pdf_path),
        model=chosen_model,
        page_count=total_pages,
        pages_processed=len(pages),
        chunk_count=len(groups),
        empty_pages=empty_pages,
        generated_at=datetime.now(UTC),
    )

    target = (
        Path(output_path).expanduser()
        if output_path is not None
        else default_output_path(pdf_path)
    )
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