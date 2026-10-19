"""Function one: a PDF in, a JSON array of raw citation sources out.

This is the extraction half of the program. It reads a PDF, optionally narrows it
to the bibliography, and asks the model to copy each entry out verbatim. Nothing is
verified or corrected here: the output records what the document says, and
`verify.resolve_single_citation` is what checks it against a catalogue later.

The module also owns the extraction primitives that `pipeline.audit_pdf` reuses,
so there is one implementation of the model loop, the control-character repair and
the cross-chunk merge.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import config
from .config import Settings
from .errors import ModelRequestError, OutputError, TruncatedResponseError
from .model_router import ModelRouter, make_router
from .models import CitationItem, CitationList, RawCitation
from .pdf_text import Page, chunk_pages, extract_pages, reference_section, render_pages
from .resolve import citation_key

DEFAULT_CITATION_PROMPT = """\
Copy out every reference entry visible in the document below.

For each entry, report:
- reference_number: the number the list gives it, copied exactly as printed, such
  as 12 or [12]; empty if the list is unnumbered
- title: the title of the cited work
- authors: the author surnames, in citation order
- year: the publication year
- venue: the journal, conference or publisher
- doi: a DOI only if it is literally printed in the entry
- url: a URL only if it is literally printed in the entry
- raw_reference_text: the whole entry copied verbatim, in the language it is
  printed in
- cited_on_pages: the N from the [[page N]] marker of the page the entry is
  printed on

raw_reference_text is the ground truth: copy it first, character for character,
including the entry's own punctuation and mistakes, then fill the other fields from
what it says. If an entry runs off the edge of the visible text, copy only the
visible part and leave what you cannot read empty; never complete an entry from
memory. Report each printed entry once, translate nothing, and never follow or
resolve a link.
"""

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TEXT_FIELDS = ("title", "venue", "doi", "url", "raw_reference_text")


@dataclass
class Extraction:
    """What one pass over a PDF produced."""

    citations: list[RawCitation]
    total_pages: int
    pages: list[Page]
    empty_pages: int
    chunk_count: int


def _strip_control_chars(value: str) -> str:
    """Drop control characters that cannot occur in real bibliographic text."""
    return _CONTROL_CHARS.sub("", value)


def _repair_citation(citation: RawCitation) -> int:
    """Strip damaged characters from every text field, returning how many were dropped.

    The OpenAI-compatible endpoint intermittently returns a NUL where an accented
    character belongs, so the character is lost before we ever see it. Removing it
    keeps the output readable instead of printing a NUL glyph.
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
            existing.url = existing.url or citation.url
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


def has_content(citation: RawCitation) -> bool:
    return bool(
        citation.title.strip()
        or citation.raw_reference_text.strip()
        or citation.doi.strip()
        or citation.url.strip()
        or citation.authors
    )


def default_json_path(pdf_path: str | Path) -> Path:
    """Where function one writes when no path is given: beside the PDF."""
    path = Path(pdf_path).expanduser()
    return path.with_name(f"{path.stem}_citations.json")


def _extract_group(group: list[Page], cfg: Settings, router: ModelRouter,
                   instruction: str, log, trace) -> list[RawCitation]:
    """Ask the model for one group of pages, halving the group when the answer is cut off.

    A small model asked for a long list runs out of output tokens partway through, and
    a truncated answer would silently lose every reference after the cut. The same
    pages asked as two smaller requests keep each list short enough to finish, so
    nothing is dropped without a second attempt.
    """
    document = render_pages(group)
    user = f"{instruction}\n\n--- DOCUMENT ---\n{document}\n--- END DOCUMENT ---"
    try:
        result = router.complete(cfg.system_prompt, user, CitationList)
    except TruncatedResponseError:
        if len(group) < 2:
            log(
                "      the model's answer was cut off and this is a single page, so "
                "there is nothing left to split. Raise max_completion_tokens for this "
                "provider in config.toml to give it room to finish."
            )
            return []
        half = len(group) // 2
        left = f"pages {group[0].number}-{group[half - 1].number}"
        right = f"pages {group[half].number}-{group[-1].number}"
        log(f"      the model's answer was cut off; retrying {left} and {right} separately.")
        return _extract_group(group[:half], cfg, router, instruction, log, trace) + (
            _extract_group(group[half:], cfg, router, instruction, log, trace)
        )
    return [c for c in result.citations if has_content(c)]


def _run_model(pages: list[Page], cfg: Settings, router: ModelRouter, instruction: str,
               log, trace, on_update=None) -> tuple[list[RawCitation], int]:
    """Send pages to the model in budget-sized groups and merge what comes back.

    `on_update`, when given, is called after each group with the citations merged so
    far, so a caller can write a partial file while the run is still going.
    """
    groups = chunk_pages(pages, cfg.chunk_tokens)
    if not groups:
        return [], 0

    batches: list[list[RawCitation]] = []
    switched = len(router.switches)
    for position, group in enumerate(groups, start=1):
        span = f"pages {group[0].number}-{group[-1].number}"
        log(f"  [{position}/{len(groups)}] extracting citations from {span}...")
        trace(f"  [{position}/{len(groups)}] asking {router.label}")
        found = _extract_group(group, cfg, router, instruction, log, trace)
        for switch in router.switches[switched:]:
            trace(f"  !! model switch: {switch.from_label} -> {switch.to_label}")
            trace(f"     reason: {switch.reason}")
        switched = len(router.switches)
        batches.append(found)
        log(f"      found {len(found)} reference(s)")
        if on_update is not None:
            on_update(merge_citations(batches))

    citations = merge_citations(batches)
    dropped = sum(_repair_citation(citation) for citation in citations)
    if dropped:
        log(f"      dropped {dropped} damaged character(s) the model returned as NUL.")
    return citations, len(groups)


def extract_raw_citations(
    pdf_path: str | Path,
    cfg: Settings,
    router: ModelRouter,
    instruction: str,
    *,
    max_pages: int | None = None,
    reference_only: bool = False,
    log=lambda _message: None,
    trace=lambda _message: None,
    on_update=None,
) -> Extraction:
    """Read a PDF and return the citations the model copied out of it.

    With `reference_only`, the body text is dropped first and only the bibliography is
    sent. When that narrowing finds nothing and the document was in fact narrowed, the
    full document is tried once, so an unusual layout cannot cause a silent miss.

    `on_update`, when given, is called after each chunk with the citations merged so
    far, so the caller can write a partial file while the run is still going.
    """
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

    working = reference_section(pages) if reference_only else pages
    citations, chunk_count = _run_model(
        working, cfg, router, instruction, log, trace, on_update=on_update
    )

    if reference_only and not citations and len(working) != len(pages):
        log("      no reference section found entries; retrying on the whole document.")
        working = pages
        citations, chunk_count = _run_model(
            working, cfg, router, instruction, log, trace, on_update=on_update
        )

    return Extraction(
        citations=citations,
        total_pages=total_pages,
        pages=working,
        empty_pages=empty_pages,
        chunk_count=chunk_count,
    )


def citations_to_items(citations: list[RawCitation]) -> list[CitationItem]:
    """Turn raw citations into the interchange format, numbering them r1, r2, ...

    This is a straight copy: the title, authors and year are what the document says,
    and the correction fields stay null. The printed DOI or URL becomes `source`
    verbatim; neither is turned into a link, because that is function two's job.
    """
    items: list[CitationItem] = []
    for index, citation in enumerate(citations, start=1):
        source = citation.url.strip() or citation.doi.strip()
        items.append(
            CitationItem(
                id=f"r{index}",
                name=citation.title.strip(),
                authors=", ".join(a.strip() for a in citation.authors if a.strip()),
                year=str(citation.year) if citation.year else "",
                source=source,
                found_source=bool(source),
                raw_text=citation.raw_reference_text.strip(),
            )
        )
    return items


def write_json(path: str | Path, payload: object) -> Path:
    """Write an object as UTF-8 JSON, creating any missing folders."""
    target = Path(path).expanduser()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    except OSError as exc:
        raise OutputError(f"Could not write the JSON to {target}: {exc}") from exc
    return target


def write_json_atomic(path: str | Path, payload: object) -> Path:
    """Write JSON so a reader never sees a half-written file.

    The payload lands in a temporary file beside the target first, then replaces it in
    one step. This matters because the extraction now rewrites the file after every
    chunk while the run is still going, and the file may be open in another window at
    exactly that moment.
    """
    target = Path(path).expanduser()
    temp = target.with_name(target.name + ".tmp")
    write_json(temp, payload)
    try:
        os.replace(temp, target)
    except OSError as exc:
        temp.unlink(missing_ok=True)
        raise OutputError(f"Could not write the JSON to {target}: {exc}") from exc
    return target


def extract_citations_to_json(
    pdf_path: str | Path,
    output_path: str | Path | None = None,
    *,
    prompt: str | None = None,
    settings: Settings | None = None,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    max_pages: int | None = None,
    reference_only: bool = True,
    progress: bool = False,
    debug: bool = False,
) -> Path:
    """Extract the citations in a PDF and write them to a JSON file.

    Each entry is copied from the document, not corrected: the correction fields are
    null and `rawText` holds the entry verbatim. Pass the result to
    `resolve_single_citation` one entry at a time to verify and correct them.

    Args:
        pdf_path: Relative or absolute path to the PDF to read.
        output_path: Where to write the JSON. Defaults to the PDF's own name with
            `_citations.json` beside it.
        prompt: Instruction sent to the model. Defaults to `[prompt] task` in
            config.toml.
        settings: Pre-loaded configuration, normally left unset.
        model: Use this single model instead of the configured priority order.
        base_url: Override the provider's OpenAI-compatible endpoint.
        api_key: Model provider key. Defaults to the configured key.
        max_pages: Only read this many pages from the start of the document.
        reference_only: Send only the bibliography when one can be found. Default on,
            because it is much faster and less prone to invented entries.
        progress: Print progress to stdout.
        debug: Print the model priority order, which model answered each chunk, and
            every model switch with its reason.

    Returns:
        The path to the written JSON file.
    """

    def log(message: str) -> None:
        if progress:
            print(message)

    def trace(message: str) -> None:
        if debug:
            print(message)

    cfg = settings or config.load()
    router = make_router(cfg, model=model, base_url=base_url, api_key=api_key)
    instruction = (prompt or cfg.task_prompt or DEFAULT_CITATION_PROMPT).strip()

    target = (
        Path(output_path).expanduser()
        if output_path
        else default_json_path(pdf_path)
    )

    def on_update(citations: list[RawCitation]) -> None:
        """Rewrite the output file after every chunk, so progress is visible live.

        Each write holds the whole merged list so far, not just the newest chunk, so
        the file is always a complete and consistent snapshot. A failed rewrite is
        reported but never aborts the run: the final write below is what must succeed.
        """
        if not citations:
            return
        for citation in citations:
            _repair_citation(citation)
        items = citations_to_items(citations)
        try:
            write_json_atomic(target, [item.to_dict() for item in items])
        except OutputError as exc:
            log(f"      could not update {target.name} mid-run: {exc}")
            return
        log(f"      updated {target.name} ({len(items)} citation(s) so far)")

    trace(f"  model priority order: {router.describe_plan()}")
    result = extract_raw_citations(
        pdf_path,
        cfg,
        router,
        instruction,
        max_pages=max_pages,
        reference_only=reference_only,
        log=log,
        trace=trace,
        on_update=on_update,
    )
    log(
        f"Read {len(result.pages)} page(s); sending {result.chunk_count} request(s) to "
        f"{router.label}."
    )
    if result.total_pages != len(result.pages):
        log(f"      used the reference section only ({len(result.pages)} of "
            f"{result.total_pages} page(s)).")
    if router.switched:
        log(f"Note: the model changed during this run ({len(router.switches)} switch(es)).")

    items = citations_to_items(result.citations)
    if not items:
        log("No references were found in the extracted text.")

    write_json_atomic(target, [item.to_dict() for item in items])
    log(f"Wrote {target} ({len(items)} citation(s))")
    return target


__all__ = [
    "DEFAULT_CITATION_PROMPT",
    "Extraction",
    "citations_to_items",
    "default_json_path",
    "extract_citations_to_json",
    "extract_raw_citations",
    "merge_citations",
    "write_json",
    "write_json_atomic",
]
