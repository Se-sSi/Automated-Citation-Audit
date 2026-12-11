"""Resolving books, which Crossref cannot do well.

Crossref indexes journal articles and, unevenly, some books and chapters. A
reference list citing "The Fearless Organization" or "Naturalistic Inquiry" is
citing a book, and searching Crossref for those titles returns a journal article
that merely mentions the book, or a different edition of it. Both look like good
matches on title and year and neither is the book that was cited.

OpenLibrary covers books properly and returns ISBNs, which is the identifier a
reader can actually use to find or order the right edition.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import requests

from .models import RawCitation, Resolution
from .resolve import (
    author_overlap,
    normalize_isbn,
    normalize_text,
    plain_record_text,
    title_similarity,
)

logger = logging.getLogger(__name__)

OPENLIBRARY_SEARCH_URL = "https://openlibrary.org/search.json"
USER_AGENT = "AutomatedCitationAudit/1.0 (student project)"

# Books are matched a little more loosely than articles. A printed year for a book
# is often the year of a particular printing or of the author's edition rather than
# the first publication, and "2nd ed." style notes shift it again.
BOOK_MATCH_THRESHOLD = 0.55
BOOK_YEAR_SLACK = 3

# How many OpenLibrary records to ask for. The title search is a phrase match, so a
# record whose own title drops the subtitle can sit below the first few rows.
_MAX_CANDIDATES = 5


# The publication year inside an OpenLibrary date: "2013", "November 16, 2004".
_YEAR_IN_DATE = re.compile(r"\b(1[5-9]\d\d|20\d\d|21\d\d)\b")


def _first(value: Any) -> str:
    if isinstance(value, list) and value:
        head = value[0]
        return plain_record_text(head) if isinstance(head, str) else ""
    return plain_record_text(value) if isinstance(value, str) else ""


def _doc_authors(doc: dict[str, Any]) -> list[str]:
    return [
        plain_record_text(str(name))
        for name in (doc.get("author_name") or [])
        if str(name).strip()
    ]


def _year_from_date(value: Any) -> int | None:
    match = _YEAR_IN_DATE.search(str(value or ""))
    return int(match.group(1)) if match else None


def _record_of(doc: dict[str, Any]) -> dict[str, Any]:
    """The fields a Resolution keeps from the record it matched.

    Mirrors the same helper in resolve.py: the catalogue's own title, authors and
    year travel with the link so a caller can report what changed.
    """
    year = doc.get("first_publish_year")
    return {
        "record_title": _first(doc.get("title")),
        "record_authors": _doc_authors(doc),
        "record_year": year if isinstance(year, int) else None,
        "record_venue": _first(doc.get("publisher")),
    }


def _doc_year(doc: dict[str, Any]) -> int | None:
    for key in ("first_publish_year", "publish_year"):
        value = doc.get(key)
        if isinstance(value, int):
            return value
        if isinstance(value, list) and value and isinstance(value[0], int):
            return value[0]
    return None


def _doc_isbns(doc: dict[str, Any]) -> list[str]:
    isbns = doc.get("isbn")
    if isinstance(isbns, list):
        return [re.sub(r"[\- ]", "", isbn) for isbn in isbns if isinstance(isbn, str)]
    return []


def _preferred_isbn(isbns: list[str]) -> str:
    """Pick the ISBN to link to, preferring the 13-digit form.

    OpenLibrary lists every ISBN a book has ever had, older 10-digit ones included.
    A 13-digit ISBN identifies the edition precisely, while a 10-digit one is shared
    by all printings of it, so it is the better thing to hand a reader who wants to
    find or order this specific book.
    """
    for isbn in isbns:
        if len(isbn) == 13 and isbn[:3] in ("978", "979"):
            return isbn
    return isbns[0] if isbns else ""


def score_book(citation: RawCitation, doc: dict[str, Any]) -> tuple[float, list[str]]:
    """Score an OpenLibrary record against a citation, and say what agreed."""
    title = title_similarity(citation.title, _first(doc.get("title")))
    authors = author_overlap(citation.authors, _doc_authors(doc))
    year = _doc_year(doc)
    wanted = citation.year
    if wanted is None or year is None:
        year_score = 0.0
    else:
        gap = abs(wanted - year)
        year_score = 1.0 if gap == 0 else (0.7 if gap <= BOOK_YEAR_SLACK else 0.0)

    score = 0.6 * title + 0.25 * authors + 0.15 * year_score
    matched: list[str] = []
    if title >= 0.75:
        matched.append("title")
    if authors >= 0.5:
        matched.append("authors")
    if year_score >= 0.7:
        matched.append("year")
    return round(score, 4), matched


# Leading words some databases print before the real title ("EBOOK: ..."). They are
# labels, not a main title, so the text after the colon is the title to search for.
# Only observed labels are listed; "Book" and "Online" can be real first words.
_TITLE_LABELS = frozenset({"ebook", "e-book"})

# A trailing edition note is not part of the title OpenLibrary stores: the record is
# "Introducing qualitative research in psychology", not "... (3rd ed.)". Searching
# with the note returns nothing, so it is dropped for the search only.
_EDITION_SUFFIX = re.compile(
    r"\s*\((?:[^()]*\b(?:ed|edn|edition|vol|volume)\b[^()]*)\)\s*[.,;]?\s*$",
    re.IGNORECASE,
)


def main_title(title: str) -> str:
    """Drop a trailing subtitle, leaving only the main title.

    OpenLibrary matches the title field as a phrase, so a record whose own title has
    no subtitle is not found when the reference list supplies one. The full title
    with its subtitle can return nothing at all, while the main title alone is a
    reliable search. A database label before the colon is dropped the other way round:
    "EBOOK: introducing ..." searches for "introducing ...", not for "EBOOK". A
    trailing edition note such as "(3rd ed.)" is dropped because catalogue records do
    not store it in the title.
    """
    title = _EDITION_SUFFIX.sub("", title).strip()
    for separator in (":", " - ", "\u2013 "):
        head, found, tail = title.partition(separator)
        if not found:
            continue
        head = head.strip()
        tail = tail.strip()
        if head and tail and head.lower() in _TITLE_LABELS:
            return tail
        if head:
            return head
    return title.strip()


class OpenLibraryResolver:
    """Find books by title, author and year, and return an ISBN and a link."""

    def __init__(
        self,
        *,
        timeout: float = 20.0,
        session: Any = None,
    ) -> None:
        self._timeout = timeout
        self._session = session or requests.Session()
        self._cache: dict[str, Resolution] = {}
        self._edition_years: dict[str, int | None] = {}

    def _request(self, url: str, params: dict[str, str] | None = None) -> Any:
        try:
            response = self._session.get(
                url,
                params=params,
                timeout=self._timeout,
                headers={"User-Agent": USER_AGENT},
            )
        except requests.RequestException as exc:
            logger.warning("OpenLibrary request failed: %s", exc)
            return None
        if response.status_code >= 400:
            logger.warning("OpenLibrary returned HTTP %s", response.status_code)
            return None
        try:
            return response.json()
        except ValueError:
            return None

    def _get(self, params: dict[str, str]) -> Any:
        return self._request(OPENLIBRARY_SEARCH_URL, params)

    def _edition_year(self, isbn: str) -> int | None:
        """The year this ISBN's edition was published, when OpenLibrary knows it.

        The work record's first_publish_year is the earliest edition, not the edition
        the ISBN identifies: the 2nd edition of a book published in 2004 would be
        "corrected" to its 1999 first edition. A reader checking the linked edition
        would find the audit's year wrong.
        """
        if isbn in self._edition_years:
            return self._edition_years[isbn]
        payload = self._request(f"https://openlibrary.org/isbn/{isbn}.json")
        year = _year_from_date(payload.get("publish_date")) if isinstance(payload, dict) else None
        self._edition_years[isbn] = year
        return year

    def _search(self, title: str, author: str) -> list[dict[str, Any]]:
        params = {
            "title": title,
            "limit": str(_MAX_CANDIDATES),
            "fields": "title,author_name,first_publish_year,isbn,key,edition_count,publisher",
        }
        if author:
            params["author"] = author
        payload = self._get(params)
        docs = payload.get("docs") if isinstance(payload, dict) else None
        return [doc for doc in docs if isinstance(doc, dict)] if isinstance(docs, list) else []

    def _docs(self, citation: RawCitation) -> tuple[str, list[dict[str, Any]]]:
        """Look the book up, retrying without a subtitle if the exact title misses.

        Returns the title that was actually searched, so the resolved JSON can report
        the terms that produced the record rather than the longer printed title.
        """
        author = citation.authors[0] if citation.authors else ""
        docs = self._search(citation.title, author)
        if docs:
            return citation.title, docs
        shortened = main_title(citation.title)
        if shortened and normalize_text(shortened) != normalize_text(citation.title):
            logger.info(
                "No OpenLibrary hit for %r; retrying as %r", citation.title, shortened
            )
            return shortened, self._search(shortened, author)
        return citation.title, docs

    def resolve(self, citation: RawCitation) -> Resolution:
        key = f"book:{normalize_text(citation.title)}|{citation.authors[:1]}|{citation.year}"
        if key in self._cache:
            return self._cache[key]

        resolution = self._resolve_uncached(citation)
        self._cache[key] = resolution
        return resolution

    def _resolve_uncached(self, citation: RawCitation) -> Resolution:
        # An ISBN printed in the entry is the strongest signal a book reference gives,
        # so it wins outright over any ISBN inferred from a catalogue record.
        printed_isbn = normalize_isbn(citation.raw_reference_text)

        searched_title, docs = self._docs(citation)

        ranked: list[tuple[float, list[str], dict[str, Any]]] = []
        for doc in docs:
            score, fields = score_book(citation, doc)
            ranked.append((score, fields, doc))
        ranked.sort(key=lambda entry: entry[0], reverse=True)

        best = ranked[0] if ranked else None
        if best and (best[0] >= BOOK_MATCH_THRESHOLD or printed_isbn):
            score, fields, doc = best
            isbns = _doc_isbns(doc)
            isbn = printed_isbn or _preferred_isbn(isbns)
            if not isbn:
                return Resolution(
                    confidence=round(score, 4),
                    matched_fields=fields,
                    reference_type="book",
                    note=(
                        "This looks like a book and the title matches an OpenLibrary "
                        "record, but that record has no ISBN, so there is nothing "
                        "reliable to link to."
                    ),
                )
            # Link through OpenLibrary's /isbn/ page rather than a title search
            # result: it resolves to the specific edition and offers lending, which
            # a search result page does not.
            landing = f"https://openlibrary.org/isbn/{isbn}"
            record = _record_of(doc)
            edition_year = self._edition_year(isbn)
            if edition_year is not None:
                record["record_year"] = edition_year
            return Resolution(
                isbn=isbn,
                landing_url=landing,
                confidence=round(score, 4),
                matched_fields=fields,
                resolved_via="openlibrary",
                database="OpenLibrary",
                method="isbn" if printed_isbn else "title",
                terms=printed_isbn or searched_title,
                reference_type="book",
                **record,
            )

        if printed_isbn:
            return Resolution(
                isbn=printed_isbn,
                landing_url=f"https://openlibrary.org/isbn/{printed_isbn}",
                confidence=1.0,
                matched_fields=["isbn"],
                resolved_via="openlibrary-isbn",
                database="OpenLibrary",
                method="isbn",
                terms=printed_isbn,
                reference_type="book",
                is_guess=True,
                note=(
                    "The ISBN is printed in your reference list, so this link is "
                    "taken straight from the PDF. OpenLibrary had no matching "
                    "catalogue record to confirm the title against."
                ),
            )

        return Resolution(
            confidence=round(best[0], 4) if best else 0.0,
            matched_fields=best[1] if best else [],
            reference_type="book",
            note=(
                "This looks like a book, but no OpenLibrary record matched the title, "
                "author and year closely enough."
            ),
        )


__all__ = [
    "BOOK_MATCH_THRESHOLD",
    "OpenLibraryResolver",
    "normalize_isbn",
    "score_book",
]
