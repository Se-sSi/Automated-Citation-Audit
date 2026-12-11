"""Function one: a PDF in, a JSON array of raw citation sources out.

This is the extraction half of the program. It reads a PDF, optionally narrows it
to the bibliography, and asks the model to copy each entry out verbatim. Nothing is
verified or corrected here: the output records what the document says, and
`verify.resolve_single_citation` is what checks it against a catalogue later.

The module also owns the shared extraction primitives: one implementation of the
model loop, the control-character repair and the cross-chunk merge.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import config
from .config import Settings
from .errors import (
    ConfigurationError,
    ModelRequestError,
    OutputError,
    RequestTooLargeError,
    TruncatedResponseError,
)
from .model_router import ModelRouter, make_router
from .models import CitationItem, CitationList, RawCitation, extracted_payload
from .pdf_text import (
    Page,
    chunk_pages,
    extract_pages,
    reference_section_start,
    render_pages,
    split_index_at_reference_boundary,
)

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# A lone surrogate cannot be encoded as UTF-8, so a model that returns one would
# crash the write. Valid characters, including the U+FFFD a damaged PDF font layer
# produces, are kept exactly as they came out of the document.
_SURROGATES = re.compile(r"[\ud800-\udfff]")
_TEXT_FIELDS = ("title", "venue", "doi", "url", "raw_reference_text")

# A reference number at the start of the entry: "[12]", "(12)" or "12.". Every form is
# limited to three digits so a year such as "2020." or a body line starting "(2024)"
# cannot be mistaken for an entry number and join the set of printed numbers.
_PRINTED_NUMBER = re.compile(r"^\s*(?:\[(\d{1,3})\]|\((\d{1,3})\)|(\d{1,3})[.)](?=\s|$))")


@dataclass
class Extraction:
    """What one pass over a PDF produced."""

    citations: list[RawCitation]
    total_pages: int
    pages: list[Page]
    chunk_count: int
    numbers: set[int]
    # False when the caller asked for the bibliography only and the PDF has no
    # references heading. Nothing was sent to the model in that case.
    found_reference_section: bool = True


def _strip_control_chars(value: str) -> str:
    """Drop control characters and lone surrogates that cannot be written as UTF-8."""
    return _SURROGATES.sub("", _CONTROL_CHARS.sub("", value))


def _repair_citation(citation: RawCitation) -> int:
    """Strip unwritable characters from every text field, returning how many were dropped.

    The OpenAI-compatible endpoint intermittently returns a NUL where an accented
    character belongs, so the character is lost before we ever see it. A lone surrogate
    would abort the UTF-8 write outright. Removing both keeps the output readable
    instead of printing a NUL glyph or crashing the run.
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


def _printed_number(raw_reference_text: str) -> int | None:
    """The number the PDF prints at the start of the entry, or None when unnumbered.

    A model occasionally leaves the Markdown list marker on the entry even though the
    prompt forbids it (`- [14] ...`). The dash is formatting, not part of the number,
    so it is stripped before the match just as `printed_numbers` strips it from the
    page text.
    """
    probe = raw_reference_text.strip().lstrip("-*+>").strip()
    match = _PRINTED_NUMBER.match(probe)
    if match is None:
        return None
    return int(match.group(1) or match.group(2) or match.group(3))


def printed_numbers(pages: list[Page]) -> set[int]:
    """The numbers the bibliography actually prints, read from the extracted text.

    The model cannot be trusted to tell a printed number from one it invented: a small
    model asked about an unnumbered list often writes "[1]", "[2]", ... and restarts at
    1 in every chunk. Reading the numbers from the text first lets the ids follow the
    PDF instead. An empty set means the list prints no numbers at all.
    """
    numbers: set[int] = set()
    for page in pages:
        for line in page.text.splitlines():
            stripped = line.strip().lstrip("-*+>").strip()
            if not stripped:
                continue
            match = _PRINTED_NUMBER.match(stripped)
            if match is not None:
                numbers.add(int(match.group(1) or match.group(2) or match.group(3)))
    return numbers


def _join_split_entry(left: RawCitation, right: RawCitation) -> RawCitation | None:
    """Join one reference that a chunk boundary cut in two, or return None.

    Chunks are contiguous page groups, so the only legitimate repeat is the entry
    that fell across the boundary: the same printed number, one text a prefix of the
    other. Anything else that merely looks alike is two printed entries and must stay
    two, which is why this is the only folding left in the merge.
    """
    number = _printed_number(left.raw_reference_text)
    if number is None or number != _printed_number(right.raw_reference_text):
        return None
    first = left.raw_reference_text.strip()
    second = right.raw_reference_text.strip()
    if not first or not second:
        return None
    if not (first.startswith(second) or second.startswith(first)):
        return None
    completed = left.model_copy(deep=True)
    if len(second) > len(first):
        completed.raw_reference_text = right.raw_reference_text
    completed.title = completed.title or right.title
    completed.venue = completed.venue or right.venue
    completed.doi = completed.doi or right.doi
    completed.url = completed.url or right.url
    if completed.year is None:
        completed.year = right.year
    for name in right.authors:
        if name not in completed.authors:
            completed.authors.append(name)
    return completed


def merge_citations(groups: list[list[RawCitation]]) -> list[RawCitation]:
    """Concatenate the chunks in order, keeping every reference they report.

    Nothing is folded by title, year or DOI: two entries that look alike are kept as
    two, as the PDF printed them. The one exception is the entry a chunk boundary cut
    in half, which is a single reference, not a duplicate; `_join_split_entry` puts the
    halves back together.
    """
    merged: list[RawCitation] = []
    for group in groups:
        if not group:
            continue
        if merged:
            joined = _join_split_entry(merged[-1], group[0])
            if joined is not None:
                merged[-1] = joined
                group = group[1:]
        merged.extend(citation.model_copy(deep=True) for citation in group)
    return merged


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
    return path.with_name(f"{path.stem}_extracted.json")


# How much of an entry's text to look for, longest first. A model may drop Markdown
# emphasis or a printed number from the copy while the rest still matches, so a shorter
# prefix is tried before giving up.
_ORDER_NEEDLE_LENGTHS = (120, 60, 30)


def _fold_for_order(value: str) -> str:
    """Case and whitespace folded, so a line break or spacing cannot hide a match."""
    return " ".join(value.casefold().split())


def _locate_entry(haystack: str, citation: RawCitation) -> int:
    """Where this entry starts in the folded page text, or -1 if it cannot be found."""
    for value in (citation.raw_reference_text, citation.title, citation.doi, citation.url):
        folded = _fold_for_order(value)
        for length in _ORDER_NEEDLE_LENGTHS:
            needle = folded[:length]
            if needle:
                position = haystack.find(needle)
                if position >= 0:
                    return position
    return -1


def _page_haystacks(pages: list[Page]) -> list[tuple[int, str, set[int]]]:
    """One folded text and its printed numbers per page, joining a split page's halves."""
    haystacks: list[tuple[int, str, set[int]]] = []
    for page in pages:
        folded = _fold_for_order(page.text)
        numbers = printed_numbers([page])
        if haystacks and haystacks[-1][0] == page.number:
            previous = haystacks[-1]
            haystacks[-1] = (page.number, f"{previous[1]}\n{folded}", previous[2] | numbers)
        else:
            haystacks.append((page.number, folded, numbers))
    return haystacks


def _document_order(pages: list[Page], citations: list[RawCitation]) -> list[RawCitation]:
    """Put each page's entries in the order that page prints them.

    A two-column page can reach the text column by column rather than line by line:
    the example manuscript's bibliography page arrives as [7]-[14], then [1]-[6], then
    [15]-[30], so copying the text in order looks as if the references were shuffled.
    The number each entry prints is the manuscript's own ordering, so a page that
    prints numbers is sorted by them. A page with no numbers is sorted by where each
    entry's text starts, because there is no better key; a number the model adds to an
    unnumbered list does not count, just as it does not become an id.

    Pages keep their document order: only the entries inside a page move. If an entry
    cannot be found in the page text, the model's order is left alone, because a
    partial sort could move a placed entry past one that should follow it.
    """
    if len(citations) < 2:
        return citations
    haystacks = _page_haystacks(pages)
    placements: list[tuple[int, int]] = []
    for citation in citations:
        for index, (_number, text, _printed) in enumerate(haystacks):
            position = _locate_entry(text, citation)
            if position >= 0:
                placements.append((index, position))
                break
        else:
            return citations

    ordered: list[RawCitation] = []
    for index in range(len(haystacks)):
        members = [
            (position, citation)
            for (page_index, position), citation in zip(placements, citations, strict=True)
            if page_index == index
        ]
        if len(members) > 1:
            printed = haystacks[index][2]
            numbers = [
                _printed_number(citation.raw_reference_text) for _position, citation in members
            ]
            numbered = all(number in printed for number in numbers)
            if numbered and len(set(numbers)) == len(numbers):
                members.sort(key=lambda pair: _printed_number(pair[1].raw_reference_text))
            else:
                members.sort(key=lambda pair: pair[0])
        ordered.extend(citation for _position, citation in members)
    return ordered


def _split_page_at_reference(page: Page) -> tuple[Page, Page] | None:
    """Split one page at the reference nearest its middle, or return None.

    Page groups are normally split at page boundaries, but a dense bibliography page
    can be too long for one answer on its own. Cutting at a line that starts a
    reference keeps both halves self-contained, so the merge does not have to repair
    an entry the cut went through. A page with no such line is left whole.
    """
    lines = page.text.splitlines(keepends=True)
    if len(lines) < 2:
        return None
    middle = len(page.text) / 2
    candidates = [
        index
        for index, line in enumerate(lines)
        if 0 < index < len(lines) - 1
        and _PRINTED_NUMBER.match(line.strip().lstrip("-*+>").strip())
    ]
    if not candidates:
        return None
    index = min(candidates, key=lambda position: abs(sum(map(len, lines[:position])) - middle))
    left = "".join(lines[:index]).strip()
    right = "".join(lines[index:]).strip()
    if not left or not right:
        return None
    return Page(number=page.number, text=left), Page(number=page.number, text=right)


def _extract_group(group: list[Page], cfg: Settings, router: ModelRouter,
                   instruction: str, log, trace) -> list[RawCitation]:
    """Ask the model for one group of pages, halving it when the request is rejected.

    A small model asked for a long list runs out of output tokens partway through, and
    a truncated answer would silently lose every reference after the cut. A provider
    can also reject the request outright as too large for its context or plan. The same
    pages asked as two smaller requests keep each list short enough to finish, so
    nothing is dropped without a second attempt.
    """
    document = render_pages(group)
    user = f"{instruction}\n\n--- DOCUMENT ---\n{document}\n--- END DOCUMENT ---"
    try:
        result = router.complete(cfg.system_prompt, user, CitationList)
    except (TruncatedResponseError, RequestTooLargeError) as exc:
        too_large = isinstance(exc, RequestTooLargeError)
        problem = (
            "the request was too large for the provider"
            if too_large
            else "the model's answer was cut off"
        )
        if len(group) == 1:
            halves = _split_page_at_reference(group[0])
            if halves is not None:
                log(
                    f"      {problem}; retrying the two halves of page "
                    f"{group[0].number} separately."
                )
                return _extract_group([halves[0]], cfg, router, instruction, log, trace) + (
                    _extract_group([halves[1]], cfg, router, instruction, log, trace)
                )
            if too_large:
                raise RequestTooLargeError(
                    f"Page {group[0].number} is still too large for the provider after "
                    "splitting, and it has no reference boundary to split on. Lower "
                    "[limits] chunk_tokens in config.toml, or raise the provider's "
                    "token or context limit."
                ) from exc
            log(
                "      the model's answer was cut off and this page has no reference "
                "boundary to split on, so its entries were lost. Raise "
                "max_completion_tokens for this provider in config.toml to give it "
                "room to finish."
            )
            return []
        half = split_index_at_reference_boundary(group, len(group) // 2)
        left = f"pages {group[0].number}-{group[half - 1].number}"
        right = f"pages {group[half].number}-{group[-1].number}"
        log(f"      {problem}; retrying {left} and {right} separately.")
        return _extract_group(group[:half], cfg, router, instruction, log, trace) + (
            _extract_group(group[half:], cfg, router, instruction, log, trace)
        )
    found = [c for c in result.citations if has_content(c)]
    if found or not printed_numbers(group):
        return found

    # Pages that print numbered entries cannot really contain none. A dense
    # two-column bibliography has made a model answer with an empty list; asking the
    # same pages again usually returns them, and the list is never silently written as
    # empty.
    log(
        "      the model returned no entries for pages that print numbered "
        "references; asking again."
    )
    try:
        retry = router.complete(cfg.system_prompt, user, CitationList)
    except (TruncatedResponseError, RequestTooLargeError):
        retry = None
    if retry is not None:
        found = [c for c in retry.citations if has_content(c)]
        if found:
            return found
    return _split_empty_group(group, cfg, router, instruction, log, trace)


def _split_empty_group(group: list[Page], cfg: Settings, router: ModelRouter,
                       instruction: str, log, trace) -> list[RawCitation]:
    """Split pages the model insists hold no entries, then ask again per part.

    The caller reaches this only when the pages print numbered references and the model
    returned an empty list twice. Asking the same dense bibliography as smaller
    requests is the last recovery before giving up. Returning `[]` here would tell the
    caller the document has no references, which is known to be false.
    """
    if len(group) == 1:
        page = group[0]
        halves = _split_page_at_reference(page)
        if halves is not None:
            log(
                f"      the model still returned no entries for page {page.number}; "
                "retrying its two halves separately."
            )
            return _extract_group([halves[0]], cfg, router, instruction, log, trace) + (
                _extract_group([halves[1]], cfg, router, instruction, log, trace)
            )
        raise ModelRequestError(
            f"The model returned no entries for page {page.number}, which prints numbered "
            "references. Try a different model, or lower [limits] chunk_tokens in "
            "config.toml."
        )
    half = split_index_at_reference_boundary(group, len(group) // 2)
    left = f"pages {group[0].number}-{group[half - 1].number}"
    right = f"pages {group[half].number}-{group[-1].number}"
    log(f"      the model still returned no entries; retrying {left} and {right} separately.")
    return _extract_group(group[:half], cfg, router, instruction, log, trace) + (
        _extract_group(group[half:], cfg, router, instruction, log, trace)
    )


def _run_model(pages: list[Page], cfg: Settings, router: ModelRouter, instruction: str,
               log, trace, numbers: set[int],
               on_update=None) -> tuple[list[RawCitation], int]:
    """Send pages to the model in budget-sized groups and merge what comes back.

    `numbers` are the entry numbers the PDF actually prints, passed on to `on_update` so
    a partial write numbers its entries the same way the final write will.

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
        found = _document_order(
            group, _extract_group(group, cfg, router, instruction, log, trace)
        )
        for switch in router.switches[switched:]:
            trace(f"  !! model switch: {switch.from_label} -> {switch.to_label}")
            trace(f"     reason: {switch.reason}")
        switched = len(router.switches)
        batches.append(found)
        log(f"      found {len(found)} reference(s)")
        if on_update is not None:
            on_update(merge_citations(batches), numbers)

    citations = merge_citations(batches)
    dropped = sum(_repair_citation(citation) for citation in citations)
    if dropped:
        log(f"      dropped {dropped} unwritable character(s) the model returned.")
    return citations, len(groups)


def extract_raw_citations(
    pdf_path: str | Path,
    cfg: Settings,
    router: ModelRouter,
    instruction: str,
    *,
    reference_only: bool = False,
    log=lambda _message: None,
    trace=lambda _message: None,
    on_update=None,
) -> Extraction:
    """Read a PDF and return the citations the model copied out of it.

    With `reference_only`, the body text is dropped first and only the bibliography is
    sent. A document with no references heading produces an empty result and no model
    request at all: an exam paper or a body-text-only PDF must never have its prose
    read as bibliography entries.

    `on_update`, when given, is called after each chunk with the citations merged so
    far, so the caller can write a partial file while the run is still going.
    """
    pages = extract_pages(pdf_path)
    total_pages = len(pages)
    if not any(page.text.strip() for page in pages):
        raise ModelRequestError(
            "No text could be read from this PDF. It is most likely a scan, so run OCR on it "
            "first, then run the audit again."
        )

    if reference_only:
        start = reference_section_start(pages)
        if start is None:
            log(
                "      no References or Bibliography heading was found, so nothing "
                "was sent to the model and the citation list is empty."
            )
            return Extraction(
                citations=[],
                total_pages=total_pages,
                pages=[],
                chunk_count=0,
                numbers=set(),
                found_reference_section=False,
            )
        working = list(pages[start:])
    else:
        working = pages

    numbers = printed_numbers(working)
    citations, chunk_count = _run_model(
        working, cfg, router, instruction, log, trace, numbers, on_update=on_update
    )

    return Extraction(
        citations=citations,
        total_pages=total_pages,
        pages=working,
        chunk_count=chunk_count,
        numbers=numbers,
    )


def _assign_ids(citations: list[RawCitation], numbers: set[int] | None = None) -> list[str]:
    """Number the entries from what the PDF prints, adding numbers only where it has none.

    A printed number is the entry's identity, so it becomes the id unchanged. When the
    list is unnumbered, the ids are 1..N in page order, which stays consistent across
    chunks because the assignment runs over the whole merged list rather than per
    request. A number printed twice is kept for both entries and disambiguated with a
    letter, so no reference is lost to a collision.

    `numbers` is the set of entry numbers the PDF actually prints. A number outside it
    was invented by the model (an unnumbered list is a common case), so it does not
    become an id: the entry is numbered in page order with the rest. Pass None to trust
    every number the text starts with.
    """
    printed = [_printed_number(citation.raw_reference_text) for citation in citations]
    if numbers is not None:
        printed = [number if number in numbers else None for number in printed]
    reserved = {number for number in printed if number is not None}
    ids: list[str] = []
    next_free = 1
    for number in printed:
        if number is None:
            while next_free in reserved:
                next_free += 1
            ids.append(f"r{next_free}")
            next_free += 1
            continue
        base = f"r{number}"
        if base not in ids:
            ids.append(base)
            next_free = max(next_free, number + 1)
            continue
        suffix = "b"
        while f"{base}{suffix}" in ids:
            suffix = chr(ord(suffix) + 1)
        ids.append(f"{base}{suffix}")
        next_free = max(next_free, number + 1)
    return ids


def citations_to_items(
    citations: list[RawCitation], *, numbers: set[int] | None = None
) -> list[CitationItem]:
    """Turn raw citations into the interchange format, numbered as the PDF numbers them.

    `id` is `r` plus the number the entry prints (`r12`); an unnumbered list is
    numbered in page order (`r1`, `r2`, ...), continuing across chunk boundaries. A
    printed number that appears twice gets a letter suffix on the second entry instead
    of being dropped. `numbers` is the set the PDF actually prints, so a number the
    model invented does not become an id; leave it None to trust every parsed number.
    This is a straight copy otherwise: the title, authors, year and venue are what the
    document says. The printed DOI or URL becomes `source` verbatim; neither is turned
    into a link, because that is function two's job.
    """
    items: list[CitationItem] = []
    for citation, citation_id in zip(citations, _assign_ids(citations, numbers), strict=True):
        source = citation.url.strip() or citation.doi.strip()
        items.append(
            CitationItem(
                id=citation_id,
                name=citation.title.strip(),
                authors=", ".join(a.strip() for a in citation.authors if a.strip()),
                year=str(citation.year) if citation.year else "",
                venue=citation.venue.strip(),
                source=source,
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
    reference_only: bool = True,
    progress: bool = False,
    debug: bool = False,
) -> Path:
    """Extract the citations in a PDF and write them to a JSON file.

    The file is an object keyed by citation id, and each value holds only the printed
    fields (`extractedName`, `extractedAuthors`, `extractedYear`, `extractedVenue`,
    `extractedSource`, `extractedRawText`). Pass one entry to
    `resolve_single_citation` to look it up and produce the matching lookup view.

    Args:
        pdf_path: Relative or absolute path to the PDF to read.
        output_path: Where to write the JSON. Defaults to the PDF's own name with
            `_extracted.json` beside it.
        prompt: Instruction sent to the model. Defaults to `[prompt] task` in
            config.toml.
        settings: Pre-loaded configuration, normally left unset.
        model: Use this single model instead of the configured priority order.
        base_url: Override the provider's OpenAI-compatible endpoint.
        api_key: Model provider key. Defaults to the configured key.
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
    instruction = (prompt or cfg.task_prompt).strip()
    if not instruction:
        raise ConfigurationError(
            "There is no instruction to send to the model: pass a non-blank prompt=... "
            "or set [prompt] task in config.toml."
        )

    target = (
        Path(output_path).expanduser()
        if output_path
        else default_json_path(pdf_path)
    )

    def on_update(citations: list[RawCitation], numbers: set[int]) -> None:
        """Rewrite the output file after every chunk, so progress is visible live.

        Each write holds the whole merged list so far, not just the newest chunk, so
        the file is always a complete and consistent snapshot. A failed rewrite is
        reported but never aborts the run: the final write below is what must succeed.
        """
        if not citations:
            return
        for citation in citations:
            _repair_citation(citation)
        items = citations_to_items(citations, numbers=numbers)
        try:
            write_json_atomic(target, extracted_payload(items))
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

    items = citations_to_items(result.citations, numbers=result.numbers)
    if not items and result.found_reference_section:
        log("No references were found in the extracted text.")

    write_json_atomic(target, extracted_payload(items))
    log(f"Wrote {target} ({len(items)} citation(s))")
    return target


__all__ = [
    "Extraction",
    "citations_to_items",
    "default_json_path",
    "extract_citations_to_json",
    "extract_raw_citations",
    "merge_citations",
    "write_json",
    "write_json_atomic",
]
