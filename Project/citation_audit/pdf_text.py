"""PDF to Markdown text, one page at a time."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .errors import PdfExtractionError

_ENCODER: object | None = None
_ENCODER_READY = False

CHARS_PER_TOKEN = 4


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


def _extract_with_pymupdf4llm(path: Path) -> list[Page]:
    import pymupdf4llm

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
    return pages


def _extract_with_pypdf(path: Path) -> list[Page]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    if reader.is_encrypted:
        raise PdfExtractionError(
            f"PDF is encrypted and cannot be read without a password: {path}. "
            "Decrypt it first, then run the audit again."
        )
    pages: list[Page] = []
    for index, page in enumerate(reader.pages, start=1):
        pages.append(Page(number=index, text=page.extract_text() or ""))
    return pages


def extract_pages(pdf_path: str | Path) -> list[Page]:
    """Convert a PDF into per-page Markdown text."""
    path = validate_pdf_path(pdf_path)
    errors: list[str] = []
    for extractor in (_extract_with_pymupdf4llm, _extract_with_pypdf):
        try:
            pages = extractor(path)
        except PdfExtractionError:
            raise
        except Exception as exc:
            errors.append(f"{extractor.__name__}: {exc}")
            continue
        if pages:
            return pages
        errors.append(f"{extractor.__name__}: produced no pages")
    detail = "; ".join(errors) if errors else "no extractor available"
    raise PdfExtractionError(f"Could not read the PDF at {path}. {detail}")


def page_token_count(pages: list[Page]) -> int:
    return sum(estimate_tokens(page.text) for page in pages)


def chunk_pages(pages: list[Page], token_budget: int) -> list[list[Page]]:
    """Group pages so each group stays within the token budget.

    A single page larger than the budget is kept whole rather than split, so no
    page is ever silently truncated.
    """
    if not pages:
        return []
    budget = max(1, token_budget)
    groups: list[list[Page]] = []
    current: list[Page] = []
    current_tokens = 0
    for page in pages:
        tokens = estimate_tokens(page.text)
        if current and current_tokens + tokens > budget:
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