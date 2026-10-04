"""Shared fixtures. No test in the default suite touches the network."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TypeVar, cast

import pytest
from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from citation_audit.models import RawCitation, Resolution

T = TypeVar("T", bound=BaseModel)

SAMPLE_PAGES = [
    (
        1,
        "A Study of Citation Practices\n\nJane Researcher\n\n"
        "1 Introduction\n\n"
        "Prior work has explored this [1]. Elsewhere we follow Smith et al. [2].\n",
    ),
    (
        2,
        "2 Related Work\n\nBuilding on the earlier survey [3], we compare methods.\n",
    ),
    (
        3,
        "References\n\n"
        "[1] A. Author, The First Paper On Things, Journal of Testing, 2019, doi:10.1234/first\n"
        "[2] B. Scholar, Second Study, vol. 4, 2021\n"
        "[3] C. Writer, Third Article, 2020\n",
    ),
]


PAGE_WIDTH = 612
PAGE_HEIGHT = 792
MARGIN = 72
FONT_SIZE = 11
LINE_HEIGHT = 14
MAX_CHARS_PER_LINE = 85
MAX_LINES_PER_PAGE = 44


def _wrap(text: str) -> list[str]:
    lines: list[str] = []
    for paragraph in text.splitlines() or [""]:
        if not paragraph.strip():
            lines.append("")
            continue
        current = ""
        for word in paragraph.split():
            while len(word) > MAX_CHARS_PER_LINE:
                if current:
                    lines.append(current)
                    current = ""
                lines.append(word[:MAX_CHARS_PER_LINE])
                word = word[MAX_CHARS_PER_LINE:]
            candidate = f"{current} {word}".strip()
            if len(candidate) > MAX_CHARS_PER_LINE:
                lines.append(current)
                current = word
            else:
                current = candidate
        lines.append(current)
    return lines


def build_pdf(path: Path, pages: list[tuple[int, str]]) -> Path:
    """Generate a small text PDF so the repo stays free of binary fixtures."""
    import pymupdf

    document = pymupdf.open()
    for number, text in pages:
        lines = _wrap(text)
        if len(lines) > MAX_LINES_PER_PAGE:
            raise ValueError(
                f"Fixture page {number} needs {len(lines)} lines but only "
                f"{MAX_LINES_PER_PAGE} fit. Shorten the fixture text."
            )
        page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        y = MARGIN + LINE_HEIGHT
        for line in lines:
            if line:
                page.insert_text((MARGIN, y), line, fontsize=FONT_SIZE)
            y += LINE_HEIGHT
    document.save(str(path))
    document.close()
    return path


@pytest.fixture
def short_pdf(tmp_path: Path) -> Path:
    return build_pdf(tmp_path / "paper.pdf", SAMPLE_PAGES)


@pytest.fixture
def long_pdf(tmp_path: Path) -> Path:
    body = "Filler sentence to inflate the page. " * 60
    pages = [(index + 1, f"Page {index + 1}\n\n{body}") for index in range(8)]
    pages.append((9, "References\n\n" + "[1] A. Author, First Paper, 2019\n"))
    return build_pdf(tmp_path / "long.pdf", pages)


@pytest.fixture
def empty_pdf(tmp_path: Path) -> Path:
    return build_pdf(tmp_path / "blank.pdf", [(1, "   ")])


@pytest.fixture
def not_a_pdf(tmp_path: Path) -> Path:
    path = tmp_path / "notes.txt"
    path.write_text("just some text", encoding="utf-8")
    return path


class FakeChat:
    """A model stand-in that returns recorded citations."""

    def __init__(self, batches: list[list[RawCitation]]) -> None:
        self._batches = batches
        self.calls: list[dict[str, str]] = []

    def complete(self, system: str, user: str, schema: type[T]) -> T:
        from citation_audit.models import CitationList

        self.calls.append({"system": system, "user": user})
        index = min(len(self.calls) - 1, len(self._batches) - 1)
        return cast(T, CitationList(citations=self._batches[index]))


class FakeResolver:
    """A link resolver stand-in with no network behind it."""

    def __init__(self, resolutions: dict[str, Resolution] | None = None) -> None:
        self._resolutions = resolutions or {}
        self.calls: list[str] = []

    def resolve(self, citation: RawCitation) -> Resolution:
        from citation_audit.resolve import citation_key

        self.calls.append(citation_key(citation))
        return self._resolutions.get(
            citation_key(citation),
            Resolution(note="No stub configured for this citation."),
        )


def resolved_doi(doi: str, *, confidence: float = 1.0) -> Resolution:
    return Resolution(
        doi=doi,
        doi_url=f"https://doi.org/{doi}",
        landing_url=f"https://doi.org/{doi}",
        confidence=confidence,
        matched_fields=["doi"],
        resolved_via="crossref-doi",
    )


@pytest.fixture
def three_citations() -> list[RawCitation]:
    return [
        RawCitation(
            title="The First Paper On Things",
            authors=["A. Author"],
            year=2019,
            venue="Journal of Testing",
            doi="10.1234/first",
            raw_reference_text="A. Author, The First Paper On Things, 2019",
            cited_on_pages=[1, 3],
        ),
        RawCitation(
            title="Second Study",
            authors=["B. Scholar"],
            year=2021,
            venue="",
            doi="",
            raw_reference_text="B. Scholar, Second Study, vol. 4, 2021",
            cited_on_pages=[1],
        ),
        RawCitation(
            title="Third Article",
            authors=["C. Writer"],
            year=2020,
            venue="",
            doi="",
            raw_reference_text="C. Writer, Third Article, 2020",
            cited_on_pages=[2],
        ),
    ]