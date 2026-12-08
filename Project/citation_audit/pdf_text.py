"""PDF to Markdown text, one page at a time.

Beyond the conversion this module owns two things the model depends on. It repairs
ligature damage, where a font draws "fi" or "fl" as one glyph under its own character
code and the extractor decodes it as punctuation ("bene!ts"), using each font's own
encoding rather than a fixed table. And it finds the reference section, so extraction
can be pointed at the bibliography instead of the whole document.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .errors import PdfExtractionError

_ENCODER: object | None = None
_ENCODER_READY = False

# Fallback for when tiktoken is not installed. English prose runs about four
# characters per token, so the estimate only has to be close: it picks the chunk
# boundaries, and a page is never split, so being a little off costs nothing.
CHARS_PER_TOKEN = 4

# Glyph names a Type1 font uses for the letter pairs it draws as one shape, mapped
# back to the letters they stand for.
_LIGATURE_GLYPHS = {
    "f_f": "ff",
    "f_i": "fi",
    "f_l": "fl",
    "f_f_i": "ffi",
    "f_f_l": "ffl",
}
_DIFFERENCES_PATTERN = re.compile(r"/Differences\s*\[(.*?)\]", re.DOTALL)
_BASEFONT_PATTERN = re.compile(r"/BaseFont\s*/([^\s/>]+)")

# Lines left behind by a page footer or a bare page number. They say nothing about
# whether the reference above them is finished, so the boundary check skips them.
_FOOTER_LINE = re.compile(r"^\s*(?:page\s+)?\d+\s*(?:/|of)\s*\d+\s*$", re.IGNORECASE)
# Uppercase only: lower-case roman letters would match ordinary words such as "mid".
_BARE_NUMBER_LINE = re.compile(r"^\s*(?:\d+|[IVXLCDM]+)\s*$")
# Entries can end without a full stop: a URL, a DOI, or a bare page range in styles
# that drop the final one.
_URL_ENDING = re.compile(r"(?:https?://|doi\.org/|10\.\d{4,}/)\S+$", re.IGNORECASE)
_PAGE_RANGE_ENDING = re.compile(r"\d+\s*[-\u2013]\s*\d+$")
_END_PUNCTUATION = (".", "!", "?", ")", "]", '"', "'")


@dataclass(frozen=True)
class Page:
    """One extracted page of the document."""

    number: int
    text: str


def _get_encoder() -> object | None:
    global _ENCODER, _ENCODER_READY
    if _ENCODER_READY:
        return _ENCODER
    _ENCODER_READY = True
    try:
        import tiktoken

        _ENCODER = tiktoken.get_encoding("cl100k_base")
    except Exception:
        _ENCODER = None
    return _ENCODER


def estimate_tokens(text: str) -> int:
    """Approximate the token count of text, using a real encoder when available."""
    encoder = _get_encoder()
    if encoder is not None:
        try:
            return len(encoder.encode(text))  # type: ignore[attr-defined]
        except Exception:
            pass
    return max(1, len(text) // CHARS_PER_TOKEN) if text else 0


def validate_pdf_path(pdf_path: str | Path) -> Path:
    """Resolve a user-supplied path and confirm it is a readable PDF."""
    path = Path(pdf_path).expanduser()
    if path.suffix.lower() != ".pdf":
        raise PdfExtractionError(f"Not a PDF file (expected a .pdf extension): {path}")
    if not path.exists():
        raise PdfExtractionError(f"No such file: {path}")
    if not path.is_file():
        raise PdfExtractionError(f"Not a file: {path}")
    return path


def _read_ligature_maps(path: Path) -> dict[str, dict[int, str]]:
    """Read each font's ligature codes straight out of the PDF.

    A Type1 font often draws "fi" and "fl" as single glyphs and gives them their own
    character codes through an encoding /Differences array. An extractor that decodes
    those codes with the font's base encoding, MacRoman for many academic PDFs,
    produces punctuation instead: ligatures come out as "bene!ts" and "re#exive".

    The meaning of a code is per font, not fixed, which is why no substitution table
    can be applied to the extracted text afterwards. Code 33 may be "fi" in one
    typeface and "ff" in the italic of the same document, so "bene!ts" and "a!ect"
    are both correct as extracted. Reading each font's own array gives the right
    answer for both.
    """
    import pymupdf

    maps: dict[str, dict[int, str]] = {}
    try:
        document = pymupdf.open(str(path))
    except Exception:
        return maps

    try:
        xrefs = {font[0] for page in document for font in page.get_fonts(full=True)}
        for xref in sorted(xrefs):
            try:
                obj = document.xref_object(xref)
            except Exception:
                continue
            match = _DIFFERENCES_PATTERN.search(obj)
            if match is None:
                continue
            base = _BASEFONT_PATTERN.search(obj)
            # xref objects carry a subset prefix such as "AAAAAE+", which a span's
            # reported font name does not, so the unprefixed name is what to key on.
            name = base.group(1).split("+")[-1] if base else ""
            found: dict[int, str] = {}
            code = 0
            for token in match.group(1).split():
                if token.isdigit():
                    code = int(token)
                    continue
                if not token.startswith("/"):
                    continue
                ligature = _LIGATURE_GLYPHS.get(token[1:])
                if ligature:
                    found[code] = ligature
                code += 1
            if not found:
                continue
            # A face can be split across several subset fonts, so merge rather than
            # replace, and let a later font disagree only about codes it redefines.
            merged = maps.setdefault(name, {})
            merged.update(found)
    finally:
        document.close()
    return maps


def _repair_ligatures(text: str, table: dict[int, str] | None) -> str:
    """Put the letters back into one ligature code, if the font says it is one."""
    if not table:
        return text
    return "".join(table.get(ord(char), char) for char in text)


def _ligature_codes(maps: dict[str, dict[int, str]]) -> frozenset[int]:
    """Every character code any font in the document uses for a ligature."""
    return frozenset(code for table in maps.values() for code in table)


def _repair_tokens(
    text: str, candidates: dict[int, set[str]], vocabulary: set[str]
) -> str:
    """Repair ligature codes in converted text, using the words the fonts confirm.

    The same code means a different ligature in different fonts, so every meaning the
    page's fonts give it is kept as a candidate and the reading that produces a word
    this document really contains is the one written. That is how "a!ect" and
    "bene!ts", both code 33, come out right: the italic face reads 33 as "ff" and the
    roman face as "fi", and only one of the two spellings is a word.

    Only a code followed by a letter is considered. That covers a code between two
    letters and a word-initial ligature such as "!ndings", while a "#" opening a
    heading is left alone because a space follows it. A reading only replaces the code
    when it spells a word the document really contains, so a quote or punctuation mark
    that happens to share the code stays as it is.
    """
    if not candidates:
        return text

    out: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if (
            ord(char) not in candidates
            or index == length - 1
            or not text[index + 1].isalpha()
        ):
            out.append(char)
            index += 1
            continue

        start = index
        while start > 0 and text[start - 1].isalpha():
            start -= 1
        end = index
        while end < length - 1 and text[end + 1].isalpha():
            end += 1
        run = text[start : end + 1]

        damaged = [position for position, c in enumerate(run) if ord(c) in candidates]
        # The word's leading letters were already copied out one character at a time on
        # the way here. Drop exactly those characters from the end of the output —
        # counting them, not slicing by position, because an earlier repair has made the
        # output longer than the input and an absolute index would cut into it. Without
        # this, "on re#exive" became "onreflexive" and "associated bene!ts" lost its "d".
        drop = index - start
        if drop:
            out = ["".join(out)[:-drop]]
        if len(damaged) == 1:
            position = damaged[0]
            head, tail = run[:position], run[position + 1 :]
            readings = [head + ligature + tail
                        for ligature in sorted(candidates[ord(run[position])])]
            known = [word for word in readings if word.lower() in vocabulary]
            if len(known) == 1:
                run = known[0]
            elif len(known) > 1:
                # More than one reading is a real word, so keep the shortest, which is
                # the ligature reading, rather than inventing a third possibility.
                run = min(known, key=len)
        # A word with two damaged codes is left as extracted. Guessing twice over is
        # worse than leaving one word wrong, and no such word occurs in practice.
        out.append(run)
        # Advance by where the input's word ended rather than by the length of what was
        # just written, since a repaired word is longer than the one it replaces.
        index = end + 1
    return "".join(out)


def _spans_of(page: object) -> list[dict]:
    """Every text span on a page, as PyMuPDF reports them."""
    raw = page.get_text("rawdict")  # type: ignore[attr-defined]
    blocks = raw.get("blocks") if isinstance(raw, dict) else None
    spans: list[dict] = []
    for block in blocks or []:
        if not isinstance(block, dict):
            continue
        for line in block.get("lines") or []:
            if not isinstance(line, dict):
                continue
            for span in line.get("spans") or []:
                if isinstance(span, dict):
                    spans.append(span)
    return spans


def _span_text(span: dict) -> str:
    chars = span.get("chars") or []
    return "".join(
        char.get("c", "") for char in chars if isinstance(char, dict)
    )


def _repair_page_ligatures(path: Path, pages: list[Page]) -> list[Page]:
    """Decode the ligature codes in the converted text, using each font's own meaning.

    The Markdown converter flattens the page and loses which font each character came
    from, which is the one thing needed to read a ligature code correctly. So the page
    is read a second time here, span by span, while the font is still known, and the
    words that come back are used as a vocabulary to repair the converted text.

    Repairing the converted text rather than replacing it keeps the headings, tables
    and emphasis the converter produced. Only a code that sits between two letters is
    touched, so real punctuation is left alone: "#" opening a heading and "|" holding
    a table together are not ligatures, because neither has a letter beside it.
    """
    import pymupdf

    maps = _read_ligature_maps(path)
    if not maps:
        return pages
    all_codes = _ligature_codes(maps)
    if not any(any(ord(char) in all_codes for char in page.text) for page in pages):
        return pages

    try:
        document = pymupdf.open(str(path))
    except Exception:
        return pages

    try:
        vocabulary: set[str] = set()
        per_page: list[dict[int, set[str]]] = []
        for page in document:
            # Every ligature each code could stand for on this page, gathered from all
            # the fonts used on it, so one code meaning two things stays two choices
            # instead of one overwriting the other.
            candidates: dict[int, set[str]] = {}
            for span in _spans_of(page):
                text = _span_text(span)
                font = span.get("font")
                table = maps.get(font) if isinstance(font, str) else None
                if not table or not text:
                    continue
                for code, ligature in table.items():
                    candidates.setdefault(code, set()).add(ligature)
                fixed = _repair_ligatures(text, table)
                vocabulary.update(re.findall(r"[a-z]+", fixed.lower()))
            per_page.append(candidates)
    except Exception:
        return pages
    finally:
        document.close()

    repaired: list[Page] = []
    for index, page in enumerate(pages):
        candidates = per_page[index] if index < len(per_page) else {}
        repaired.append(
            Page(
                number=page.number,
                text=_repair_tokens(page.text, candidates, vocabulary),
            )
        )
    return repaired


def _extract_with_pymupdf4llm(path: Path) -> list[Page]:
    import pymupdf
    import pymupdf4llm

    document = pymupdf.open(str(path))
    try:
        if document.needs_pass:
            raise PdfExtractionError(
                f"PDF is encrypted and cannot be read without a password: {path}. "
                "Decrypt it first, then run the audit again."
            )
    finally:
        document.close()

    result = pymupdf4llm.to_markdown(str(path), page_chunks=True, show_progress=False)
    if not isinstance(result, list):
        raise PdfExtractionError("Expected per-page chunks but the extractor returned plain text.")
    pages: list[Page] = []
    for index, chunk in enumerate(result, start=1):
        if not isinstance(chunk, dict):
            continue
        metadata = chunk.get("metadata")
        raw_number = metadata.get("page_number") if isinstance(metadata, dict) else None
        number = raw_number if isinstance(raw_number, int) else index
        pages.append(Page(number=number, text=str(chunk.get("text") or "")))
    return _repair_page_ligatures(path, pages)


def extract_pages(pdf_path: str | Path) -> list[Page]:
    """Convert a PDF into per-page Markdown text."""
    path = validate_pdf_path(pdf_path)
    try:
        pages = _extract_with_pymupdf4llm(path)
    except PdfExtractionError:
        raise
    except Exception as exc:
        raise PdfExtractionError(f"Could not read the PDF at {path}. {exc}") from exc
    if not pages:
        raise PdfExtractionError(f"Could not read the PDF at {path}. No pages were found.")
    return pages


def page_ends_reference(page: Page) -> bool:
    """Whether the page's last real line finishes a bibliography entry.

    Used only to choose chunk boundaries. Entries end with a full stop, a closing
    bracket, a URL or a page range; a page that ends without one is holding a
    half-finished entry, and starting a new request there would cut that entry in two.
    """
    lines = [line.strip() for line in page.text.splitlines() if line.strip()]
    while lines and (_FOOTER_LINE.match(lines[-1]) or _BARE_NUMBER_LINE.match(lines[-1])):
        lines.pop()
    if not lines:
        return True
    last = lines[-1]
    if last.endswith("-"):
        return False
    if _URL_ENDING.search(last) or _PAGE_RANGE_ENDING.search(last):
        return True
    return last.endswith(_END_PUNCTUATION)


def split_index_at_reference_boundary(pages: list[Page], preferred: int) -> int:
    """The boundary nearest `preferred` where the left group ends a reference.

    The caller falls back to `preferred` when every boundary cuts an entry, because a
    cut-off answer still has to be split somewhere. The two halves can then be joined
    again by `merge_citations` if both report the entry.
    """
    if len(pages) < 2:
        return preferred
    preferred = min(max(preferred, 1), len(pages) - 1)
    for distance in range(len(pages)):
        for index in (preferred - distance, preferred + distance):
            if 1 <= index < len(pages) and page_ends_reference(pages[index - 1]):
                return index
    return preferred


def chunk_pages(pages: list[Page], token_budget: int) -> list[list[Page]]:
    """Group pages so each group stays within the token budget.

    A budget of zero or less means no limit: every page goes in one group, so the
    whole document is sent in a single request and nothing is split. With a positive
    budget, a single page larger than it is kept whole rather than split, so no page
    is ever silently truncated.

    A page boundary is not used when the page before it ends in the middle of an
    entry: the next page joins the current group instead, so the model always sees
    the whole reference. That can push a group past the budget by a page, which is
    far cheaper than a continuation the model never sees. The overrun is capped at
    twice the budget, after which the boundary is used regardless.
    """
    if not pages:
        return []
    if token_budget <= 0:
        return [pages]
    budget = token_budget
    groups: list[list[Page]] = []
    current: list[Page] = []
    current_tokens = 0
    for page in pages:
        tokens = estimate_tokens(page.text)
        if current and current_tokens + tokens > budget:
            safe = page_ends_reference(current[-1]) or current_tokens >= budget * 2
            if safe:
                groups.append(current)
                current = []
                current_tokens = 0
        current.append(page)
        current_tokens += tokens
    if current:
        groups.append(current)
    return groups


def render_pages(pages: list[Page]) -> str:
    """Flatten pages into the text block handed to the model."""
    return "\n\n".join(f"[[page {page.number}]]\n{page.text}" for page in pages)


def strip_accents(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


# Headings that introduce a bibliography. Matched against a whole line, so an
# in-text mention such as "as the references show" does not count as a heading.
_REFERENCE_HEADINGS = frozenset(
    {
        "references",
        "bibliography",
        "works cited",
        "literature cited",
        "cited references",
        "references cited",
        "reference list",
        "list of references",
        "references and notes",
    }
)

# Section numbering in front of a heading: "8.", "8 References", "1.1 References",
# "IV. References". Dropped so the heading word can be matched on its own.
_LEADING_NUMBERING = re.compile(
    r"^(?:[0-9]+(?:\.[0-9]+)*|[ivxlcdm]+)[.)]?\s+", re.IGNORECASE
)


def _heading_name(line: str) -> str:
    """Reduce a line to the bare heading it spells, or empty if it is not one."""
    text = line.strip().lstrip("#").strip()
    text = text.strip("*_ ").strip()
    text = _LEADING_NUMBERING.sub("", text)
    text = text.removesuffix(":")
    return text.strip().lower()


def reference_section_start(pages: list[Page]) -> int | None:
    """The index of the page whose text holds the bibliography heading, or None.

    Only a line that is nothing but a known heading counts, and the last such line
    wins, because a table of contents also lists the heading long before the section
    itself.
    """
    start: int | None = None
    for index, page in enumerate(pages):
        if any(_heading_name(line) in _REFERENCE_HEADINGS for line in page.text.splitlines()):
            start = index
    return start


def reference_section(pages: list[Page]) -> list[Page]:
    """The pages from the bibliography heading to the end of the document.

    The reference list is all a citation extractor needs, and sending the body text
    as well is both slower and an invitation to hallucinate an entry from prose. Only
    a line that is nothing but a known heading counts, and the last such line wins,
    because a table of contents also lists "References" long before the section
    itself.

    When no heading is found, every page is returned: callers that need to tell "no
    bibliography" apart from "the whole file is the bibliography" use
    `reference_section_start` instead.
    """
    start = reference_section_start(pages)
    if start is None or start == 0:
        return list(pages)
    return list(pages[start:])