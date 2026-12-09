"""Turning a citation into a verified, downloadable link.

The model only reads references. This module finds the links, using Crossref as the
primary source, OpenAlex as a fallback when Crossref has nothing (OpenAlex also
indexes books and chapters Crossref misses), and OpenLibrary for books in `books.py`.
Each accepted record carries where it came from, how it was found and what kind of
work it is, so the resolved JSON can show its working.
"""

from __future__ import annotations

import difflib
import html
import logging
import re
import time
from typing import Any

import requests

from .models import RawCitation, Resolution

logger = logging.getLogger(__name__)

CROSSREF_WORKS_URL = "https://api.crossref.org/works"
OPENALEX_WORKS_URL = "https://api.openalex.org/works"

DEFAULT_MATCH_THRESHOLD = 0.75
# Minimum seconds between requests to Crossref and OpenAlex. 0.34s is roughly three
# requests per second, which is the free "polite pool" limit Crossref applies to the
# list and search requests this tool makes (get-by-DOI is allowed 10/s). OpenAlex
# allows 10/s without a key and 30/s with a free key, so Crossref's list limit is the
# binding one. Setting [resolution] mailto opts into that free polite pool; without
# it the public pool is 1 list request per second.
POLITE_POOL_INTERVAL = 0.34
MAX_BACKOFF_SECONDS = 30.0
USER_AGENT = "AutomatedCitationAudit/1.0 (student project)"

# How many candidates to ask Crossref for. A small row count is not enough: when a
# venue string competes with the title in the query, the right record often sits
# below the first few rows, so a strict pass over a short list never sees it.
CROSSREF_MAX_CANDIDATES = 10

# Second pass, used only when the strict pass finds nothing good enough. Reference
# lists are often mistyped, so a second, deliberately forgiving attempt finds papers
# the strict pass rejects. Anything it produces is reported as a guess, never as a
# verified match.
RELAXED_MATCH_THRESHOLD = 0.55
RELAXED_MAX_CANDIDATES = 10
RELAXED_YEAR_CONFLICT_GAP = 8

_DOI_PATTERN = re.compile(r"10\.\s?\d{4,9}\s?/\s?[^\s\"'<>,;]+", re.IGNORECASE)
_ISBN_PATTERN = re.compile(r"\b97[89][\d\- ]{10,17}\b")
_NON_WORD_PATTERN = re.compile(r"[^a-z0-9\s]+")
_WHITESPACE_PATTERN = re.compile(r"\s+")
# Inline markup a catalogue record can carry in a title, such as <i> or <sub>. The
# pattern needs a letter straight after "<", so a title that prints a real less-than
# sign ("x < y") is left alone.
_TAG_PATTERN = re.compile(r"</?[a-zA-Z][^<>]*>")

# Publisher and edition words in a reference's venue field mark it as a book.
# Crossref searches for book titles otherwise return articles about the book, which
# match on title and year and are not the cited work.
_BOOK_VENUE_WORDS = (
    "press",
    "publisher",
    "publishing",
    "wiley",
    "sage",
    "springer",
    "mcgraw",
    "pearson",
    "cambridge",
    "routledge",
    "palgrave",
    "addison-wesley",
    "open university",
    "edition",
    "ed.",
    "vol.",
    "isbn",
)

TITLE_WEIGHT = 0.6
AUTHOR_WEIGHT = 0.25
YEAR_WEIGHT = 0.15

# Years of disagreement tolerated before two records are treated as different
# works. One year of slack covers preprint-versus-publication dates.
YEAR_CONFLICT_GAP = 2

# Two candidates within this score of each other are treated as a tie. A tie
# between different DOIs means the evidence cannot identify one work.
AMBIGUITY_DELTA = 0.02

# A candidate published somewhere the reference list never mentions is evidence
# against it. Two references by the same team, one year apart, share their title's
# main clause and their author list, and title similarity actually ranks the wrong
# one of the pair higher. The venue is what tells them apart: a citation printing
# "Empirical Software Engineering" against a record in "Journal of Software:
# Evolution and Process" shares only the word "software".
#
# So a low overlap between the printed venue and the record's own container-title
# demotes a match to a guess. It never discards the candidate, because the venue
# strings in reference lists are unreliable and the correct record is still the
# best-ranked one; only the claim about it is weakened.
_VENUE_STOPWORDS = frozenset(
    {
        "journal", "journals", "proceedings", "proc", "the", "of", "in", "and",
        "for", "on", "international", "annual", "vol", "volume",
        "pp", "part", "series", "quarterly", "bulletin", "transactions",
        "conference", "symposium", "workshop", "issue",
        "edition", "ed", "press", "publishing", "publisher",
    }
)
VENUE_MIN_TOKENS = 2
VENUE_CONFLICT_CONTAINMENT = 0.34
VENUE_CONFLICT_DISCOUNT = 0.7
# A venue written entirely in words this short is an abbreviation, not a real name.
ABBREVIATED_TOKEN_MAX = 5

# A printed DOI is strong evidence, but it is not proof. Reference lists carry
# typos in DOIs, and a DOI that resolves can still belong to a different paper
# entirely, so the record is compared with the citation before it is trusted.
PRINTED_DOI_MIN_SCORE = 0.6

# Crossref work types that can stand in for a book. Everything else is an article,
# a chapter or something that is not a citable work at all.
BOOK_WORK_TYPES = frozenset(
    {
        "book",
        "monograph",
        "edited-book",
        "reference-book",
        "book-set",
        "book-chapter",
        "book-section",
        "book-part",
        "book-track",
    }
)

# Types that are never the work a reference list is citing, whatever the title says.
NON_WORK_TYPES = frozenset(
    {
        "dataset",
        "component",
        "peer-review",
        "grant",
        "standard",
        "other",
        "component-list",
    }
)

# The small vocabulary reported as `referenceType`. Crossref's `type` and OpenAlex's
# `type_crossref` share most names; OpenAlex's coarser `type` adds the rest. Anything
# not listed is "other": a real record, but not a kind this tool distinguishes.
REFERENCE_TYPES = {
    "journal-article": "article",
    "article": "article",
    "proceedings-article": "conference-paper",
    "conference-paper": "conference-paper",
    "book": "book",
    "monograph": "book",
    "edited-book": "book",
    "reference-book": "book",
    "book-set": "book",
    "book-chapter": "book-chapter",
    "book-section": "book-chapter",
    "book-part": "book-chapter",
    "book-track": "book-chapter",
    "dissertation": "thesis",
    "thesis": "thesis",
    "report": "report",
    "posted-content": "preprint",
    "preprint": "preprint",
    "webpage": "webpage",
    "dataset": "other",
    "peer-review": "other",
    "standard": "other",
    "component": "other",
    "other": "other",
}


def reference_type_of(item: dict[str, Any]) -> str:
    """Map a catalogue record's own type onto the reference-type vocabulary."""
    value = str(item.get("type_crossref") or item.get("type") or "").strip().lower()
    return REFERENCE_TYPES.get(value, "other")


def _openalex_candidate(item: dict[str, Any]) -> dict[str, Any]:
    """Rewrite an OpenAlex work as the Crossref-shaped record the scorer reads.

    A translation, not a second scoring path: title, author, year and venue mean the
    same thing in both catalogues, so one matcher can judge both and the conservative
    rules already agreed for Crossref apply unchanged.
    """
    location = item.get("primary_location")
    venue = ""
    landing = ""
    if isinstance(location, dict):
        source = location.get("source")
        if isinstance(source, dict):
            venue = plain_record_text(str(source.get("display_name") or ""))
        landing = str(location.get("landing_page_url") or "")
    best = item.get("best_oa_location")
    if isinstance(best, dict) and not landing:
        landing = str(best.get("landing_page_url") or "")

    doi = str(item.get("doi") or "")
    prefix = "https://doi.org/"
    if doi.lower().startswith(prefix):
        doi = doi[len(prefix) :]

    year = item.get("publication_year")
    authors: list[dict[str, str]] = []
    for authorship in item.get("authorships") or []:
        if not isinstance(authorship, dict):
            continue
        author = authorship.get("author")
        if isinstance(author, dict) and isinstance(author.get("display_name"), str):
            name = plain_record_text(author["display_name"])
            if name:
                authors.append({"given": "", "family": name})

    return {
        "DOI": doi,
        "title": [plain_record_text(str(item.get("display_name") or item.get("title") or ""))],
        "author": authors,
        "issued": {"date-parts": [[year]]} if isinstance(year, int) else {},
        "container-title": [venue] if venue else [],
        "URL": landing,
        "type": str(item.get("type_crossref") or item.get("type") or ""),
    }


def normalize_text(value: str) -> str:
    """Lowercase, strip accents and punctuation, and collapse whitespace."""
    if not value:
        return ""
    from .pdf_text import strip_accents

    folded = strip_accents(value).lower()
    cleaned = _NON_WORD_PATTERN.sub(" ", folded)
    return _WHITESPACE_PATTERN.sub(" ", cleaned).strip()


def normalize_doi(value: str) -> str:
    """Pull a bare DOI out of arbitrary text, or return an empty string.

    Reference lists break DOIs across lines, which can leave a space after the
    "10." or after the prefix slash, as in "doi:10. 1109/ICSE.2021.9559054".
    Those spaces are not part of the DOI, so they are removed before matching.
    """
    if not value:
        return ""
    match = _DOI_PATTERN.search(value)
    if not match:
        return ""
    doi = re.sub(r"\s", "", match.group(0)).rstrip(".,;)")
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:", "doi "):
        if doi.lower().startswith(prefix):
            doi = doi[len(prefix) :]
    return doi.strip().lower()


def normalize_isbn(value: str) -> str:
    """Pull a bare ISBN out of arbitrary text, or return an empty string.

    Books are identified by ISBN rather than DOI, so a printed ISBN is the one
    identifier in a book reference that can be trusted without a second source.

    Text belonging to a DOI is skipped first. SAGE, among others, builds chapter DOIs
    from the parent book's ISBN, so "Interpretative phenomenological analysis" prints
    as "doi:10.4135/9781526405555.n12". The 9781526405555 in there is the handbook's
    ISBN, not this chapter's, and matching on it links a single chapter to the whole
    book it sits in.
    """
    if not value:
        return ""
    return _first_isbn(_DOI_PATTERN.sub(" ", value))


def _first_isbn(text: str) -> str:
    match = _ISBN_PATTERN.search(text)
    return re.sub(r"[\- ]", "", match.group(0)) if match else ""


def looks_like_book(citation: RawCitation) -> bool:
    """True when a citation looks like a book rather than a journal article.

    Only the signals a printed reference actually gives us: a publisher or an
    edition note in the venue field, or an ISBN in the entry itself.
    """
    if normalize_isbn(citation.raw_reference_text):
        return True
    venue = (citation.venue or "").lower()
    return bool(venue) and any(word in venue for word in _BOOK_VENUE_WORDS)


def citation_key(citation: RawCitation) -> str:
    """A stable identity for a citation, used to merge duplicates."""
    doi = normalize_doi(citation.doi)
    if doi:
        return f"doi:{doi}"
    title = normalize_text(citation.title)
    if not title:
        raw = normalize_text(citation.raw_reference_text)
        return f"raw:{raw[:120]}"
    return f"title:{title}|{citation.year or ''}"


def title_similarity(left: str, right: str) -> float:
    """Blend whole-string similarity with token overlap, in the range 0..1."""
    a = normalize_text(left)
    b = normalize_text(right)
    if not a or not b:
        return 0.0
    sequence = difflib.SequenceMatcher(None, a, b).ratio()
    a_tokens = set(a.split())
    b_tokens = set(b.split())
    if not a_tokens or not b_tokens:
        return sequence
    overlap = len(a_tokens & b_tokens) / len(a_tokens | b_tokens)
    return max(sequence, overlap)


def author_overlap(wanted: list[str], found: list[str]) -> float:
    """Fraction of the citation's authors present in the candidate's authors."""
    wanted_norm = {normalize_text(name) for name in wanted if normalize_text(name)}
    if not wanted_norm:
        return 0.0
    found_norm = {normalize_text(name) for name in found if normalize_text(name)}
    if not found_norm:
        return 0.0
    hits = 0
    for name in wanted_norm:
        if any(name == candidate or name in candidate.split() for candidate in found_norm):
            hits += 1
    return hits / len(wanted_norm)


def year_agreement(wanted: int | None, found: int | None) -> float:
    if wanted is None or found is None:
        return 0.0
    if wanted == found:
        return 1.0
    return 0.6 if abs(wanted - found) == 1 else 0.0


def year_conflict(wanted: int | None, found: int | None, gap: int = YEAR_CONFLICT_GAP) -> bool:
    """True when two known years are too far apart to be the same work.

    A weighted score cannot express this. Year is worth at most YEAR_WEIGHT, so
    a perfect title and author list would still clear the threshold on their
    own while the record is from a completely different decade. Linking a 2017
    paper to a 2025 record is worse than reporting nothing, so treat a large gap
    as disqualifying rather than merely costing points.

    The relaxed pass widens `gap`, because a mistyped year in a reference list is
    common and should not rule the paper out.
    """
    if wanted is None or found is None:
        return False
    return abs(wanted - found) >= gap


def _venue_tokens(value: str) -> set[str]:
    """Reduce a venue name to the words that can identify it.

    Words like "Journal" or "Proceedings of the" are dropped because they appear in
    almost every venue and carry no information, and very short fragments are dropped
    because a reference list often abbreviates them ("J. Softw. Evol. Process.").
    """
    return {
        token
        for token in normalize_text(value).split()
        if len(token) > 2 and token not in _VENUE_STOPWORDS
    }


def venue_conflict(citation_venue: str, candidate_venue: str) -> bool:
    """True when a record is published somewhere the citation never mentions.

    Only judged when both sides carry enough words to compare. A venue printed as an
    abbreviation has too few to trust, and silence is not evidence of a conflict.
    """
    wanted = _venue_tokens(citation_venue)
    found = _venue_tokens(candidate_venue)
    if len(wanted) < VENUE_MIN_TOKENS or len(found) < VENUE_MIN_TOKENS:
        return False
    # An abbreviated venue cannot be compared honestly. A citation printing "J. Softw.
    # Evol. Proc." shares no whole word with the record's "Journal of Software:
    # Evolution and Process", so it would read as a conflict and quietly downgrade a
    # correct match.
    if all(len(token) <= ABBREVIATED_TOKEN_MAX for token in wanted):
        return False
    containment = len(wanted & found) / len(wanted)
    return containment <= VENUE_CONFLICT_CONTAINMENT


def score_match(
    citation: RawCitation,
    candidate_title: str,
    candidate_authors: list[str],
    candidate_year: int | None,
) -> tuple[float, list[str]]:
    """Score how well a candidate matches a citation, and say what agreed."""
    title = title_similarity(citation.title, candidate_title)
    authors = author_overlap(citation.authors, candidate_authors)
    year = year_agreement(citation.year, candidate_year)
    score = TITLE_WEIGHT * title + AUTHOR_WEIGHT * authors + YEAR_WEIGHT * year
    matched: list[str] = []
    if title >= 0.75:
        matched.append("title")
    if authors >= 0.5:
        matched.append("authors")
    if year >= 0.6:
        matched.append("year")
    return round(score, 4), matched


def _guess_note(citation: RawCitation, resolution: Resolution) -> str:
    """Say plainly that this is a guess, and exactly what was wrong with the match."""
    problems: list[str] = []
    if citation.year and "year" not in resolution.matched_fields:
        problems.append(f"the printed year ({citation.year}) is not this record's year")
    if "title" not in resolution.matched_fields:
        problems.append("the title only resembles the record")
    if citation.authors and "authors" not in resolution.matched_fields:
        problems.append("the author list does not match")
    detail = "; ".join(problems) or (
        "no record matched closely enough to call verified, and this one only "
        f"scored {resolution.confidence:.2f}"
    )
    return (
        f"GUESS, not a verified match, because {detail}. This is our best guess at the "
        "paper you meant, so check the title, authors and year before you rely on it."
    )


def plain_record_text(value: str) -> str:
    """Turn a catalogue string into the text it is meant to display.

    Publishers deposit titles and names with HTML escapes, sometimes escaped twice:
    Crossref holds `&amp;#x201C;Active listening&amp;#x201D;` for a title whose first
    character is a curly quote, and other records carry `&lt;i&gt;` or `<sub>`. Copying
    that into the resolved JSON shows the marking, not the title. Unescaping until the
    string stops changing decodes one or two layers; what is left in angle brackets is
    inline markup and is dropped.
    """
    text = value
    for _ in range(3):
        decoded = html.unescape(text)
        if decoded == text:
            break
        text = decoded
    return _TAG_PATTERN.sub("", text).strip()


def _first(value: Any) -> str:
    if isinstance(value, list) and value:
        head = value[0]
        return plain_record_text(head) if isinstance(head, str) else ""
    return plain_record_text(value) if isinstance(value, str) else ""


def _crossref_authors(item: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for author in item.get("author") or []:
        if not isinstance(author, dict):
            continue
        name = " ".join(
            part for part in (author.get("given"), author.get("family")) if isinstance(part, str)
        ).strip()
        if name:
            names.append(plain_record_text(name))
    return names


def _crossref_year(item: dict[str, Any]) -> int | None:
    for field in ("published-print", "published-online", "issued", "created"):
        block = item.get(field)
        if isinstance(block, dict):
            parts = block.get("date-parts")
            if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
                value = parts[0][0]
                if isinstance(value, int):
                    return value
    return None


def _record_of(item: dict[str, Any]) -> dict[str, Any]:
    """The fields a Resolution keeps from the record it matched.

    They are carried separately from the citation so a caller can show what the
    catalogue says alongside what the document printed, and report the difference as
    a correction.
    """
    return {
        "record_title": _first(item.get("title")),
        "record_authors": _crossref_authors(item),
        "record_year": _crossref_year(item),
        "record_venue": _first(item.get("container-title")),
    }


def _candidate_is_usable(citation: RawCitation, candidate: dict[str, Any]) -> bool:
    """Reject records that cannot be the work this reference is citing.

    Two failures are worth catching here. A reference to a book matches, on title
    and year, a journal article that merely discusses the book; and a citation can
    match a dataset, a peer review or a standard, which are never the cited work
    however well the titles line up. Both look like excellent matches on score.
    """
    candidate_type = str(candidate.get("type") or "")
    if candidate_type in NON_WORK_TYPES:
        return False
    return not (looks_like_book(citation) and candidate_type not in BOOK_WORK_TYPES)


class CrossrefResolver:
    """Resolve citations through Crossref, with an optional OpenAlex pass."""

    def __init__(
        self,
        *,
        mailto: str | None = None,
        openalex_api_key: str | None = None,
        threshold: float = DEFAULT_MATCH_THRESHOLD,
        timeout: float = 20.0,
        max_candidates: int = CROSSREF_MAX_CANDIDATES,
        min_interval: float = POLITE_POOL_INTERVAL,
        session: Any = None,
    ) -> None:
        self._mailto = mailto
        self._openalex_api_key = openalex_api_key
        self._threshold = threshold
        self._timeout = timeout
        self._max_candidates = max(1, max_candidates)
        self._min_interval = min_interval
        self._session = session or requests.Session()
        self._cache: dict[str, Resolution] = {}
        self._last_request = 0.0

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_request = time.monotonic()

    def _get(self, url: str, params: dict[str, str]) -> Any:
        attempt = 0
        while True:
            self._throttle()
            try:
                response = self._session.get(
                    url,
                    params=params,
                    timeout=self._timeout,
                    headers={"User-Agent": USER_AGENT},
                )
            except requests.RequestException as exc:
                if attempt >= 3:
                    logger.warning("Request to %s failed: %s", url, exc)
                    return None
                time.sleep(min(2**attempt, MAX_BACKOFF_SECONDS))
                attempt += 1
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if attempt >= 3:
                    logger.warning("Giving up on %s after HTTP %s", url, response.status_code)
                    return None
                retry_after = response.headers.get("Retry-After")
                delay = 2**attempt
                if isinstance(retry_after, str) and retry_after.strip().isdigit():
                    delay = float(retry_after)
                time.sleep(min(delay, MAX_BACKOFF_SECONDS))
                attempt += 1
                continue
            if response.status_code >= 400:
                logger.warning("HTTP %s from %s", response.status_code, url)
                return None
            try:
                return response.json()
            except ValueError:
                return None

    def _base_params(self) -> dict[str, str]:
        return {"mailto": self._mailto} if self._mailto else {}

    def _resolve_by_doi(self, doi: str) -> tuple[Resolution | None, dict[str, Any] | None]:
        payload = self._get(f"{CROSSREF_WORKS_URL}/{doi}", self._base_params())
        if not isinstance(payload, dict):
            return None, None
        item = payload.get("message")
        return (None, item) if not isinstance(item, dict) else (Resolution(), item)

    def _query_terms(self, citation: RawCitation, *, relaxed: bool) -> str:
        """The bibliographic query sent to Crossref or OpenAlex.

        The title leads the query. A conference venue is a long string of its own,
        so letting it into the query alongside the title pushes the correct record
        out of the results entirely. It is added only when the title is too short to
        search on.
        """
        parts = [citation.title, " ".join(citation.authors[:3])]
        if len(normalize_text(citation.title)) < 25:
            parts.append(citation.venue)
        if not relaxed:
            # A year the citation got wrong actively pushes the right record down
            # the catalogue's ranking, so only the strict pass sends one.
            parts.append(str(citation.year or ""))
        query = " ".join(part for part in parts if part).strip()
        if not query:
            query = normalize_text(citation.raw_reference_text)[:400]
        return query

    def _crossref_candidates(self, query: str, *, relaxed: bool) -> list[dict[str, Any]]:
        if not query:
            return []
        params = self._base_params()
        params.update(
            {
                "query.bibliographic": query,
                "rows": str(RELAXED_MAX_CANDIDATES if relaxed else self._max_candidates),
            }
        )
        payload = self._get(CROSSREF_WORKS_URL, params)
        if not isinstance(payload, dict):
            return []
        message = payload.get("message")
        items = message.get("items") if isinstance(message, dict) else None
        return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []

    def _openalex_params(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        """OpenAlex accepts anonymous requests; a key only raises the daily budget."""
        params = dict(extra or {})
        if self._openalex_api_key:
            params["api_key"] = self._openalex_api_key
        return params

    def _openalex_by_doi(self, doi: str) -> dict[str, Any] | None:
        payload = self._get(
            f"{OPENALEX_WORKS_URL}/https://doi.org/{doi}", self._openalex_params()
        )
        if not isinstance(payload, dict) or not payload.get("id"):
            return None
        return payload

    def _openalex_search(self, query: str) -> list[dict[str, Any]]:
        if not query:
            return []
        payload = self._get(
            OPENALEX_WORKS_URL,
            self._openalex_params(
                {"search": query, "per-page": str(CROSSREF_MAX_CANDIDATES)}
            ),
        )
        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            return []
        return [_openalex_candidate(item) for item in results if isinstance(item, dict)]

    def _enrich_from_openalex(self, resolution: Resolution) -> None:
        if not self._openalex_api_key or not resolution.doi:
            return
        payload = self._get(
            OPENALEX_WORKS_URL,
            {"filter": f"doi:{resolution.doi}", "api_key": self._openalex_api_key},
        )
        items = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(items, list) or not items or not isinstance(items[0], dict):
            return
        item = items[0]
        best = item.get("best_oa_location")
        if isinstance(best, dict) and isinstance(best.get("pdf_url"), str):
            resolution.oa_pdf_url = best["pdf_url"]
            if best.get("is_oa"):
                resolution.note = "Open access copy available."
        if not resolution.landing_url:
            primary = item.get("primary_location")
            if isinstance(primary, dict) and isinstance(primary.get("landing_page_url"), str):
                resolution.landing_url = primary["landing_page_url"]

    def resolve(self, citation: RawCitation) -> Resolution:
        key = citation_key(citation)
        if key in self._cache:
            return self._cache[key]

        resolution = self._resolve_uncached(citation)
        self._cache[key] = resolution
        return resolution

    def _rank(
        self,
        citation: RawCitation,
        candidates: list[dict[str, Any]],
        *,
        relaxed: bool = False,
    ) -> tuple[list[tuple[float, list[str], dict[str, Any]]], set[int | None]]:
        """Score every candidate, best first, plus the years that were rejected.

        Duplicates of the same work are collapsed by DOI so that a record
        repeated in the response cannot look like a rival.
        """
        best_by_doi: dict[str, tuple[float, list[str], dict[str, Any]]] = {}
        without_doi: list[tuple[float, list[str], dict[str, Any]]] = []
        conflict_years: set[int | None] = set()
        gap = RELAXED_YEAR_CONFLICT_GAP if relaxed else YEAR_CONFLICT_GAP

        for candidate in candidates:
            if not _candidate_is_usable(citation, candidate):
                continue
            year = _crossref_year(candidate)
            score, fields = score_match(
                citation,
                _first(candidate.get("title")),
                _crossref_authors(candidate),
                year,
            )
            if year_conflict(citation.year, year, gap):
                conflict_years.add(year)
                continue
            entry = (score, fields, candidate)
            doi = normalize_doi(str(candidate.get("DOI") or ""))
            if not doi:
                without_doi.append(entry)
            elif doi not in best_by_doi or score > best_by_doi[doi][0]:
                best_by_doi[doi] = entry

        ranked = sorted(
            [*best_by_doi.values(), *without_doi],
            key=lambda entry: entry[0],
            reverse=True,
        )
        return ranked, conflict_years

    def _resolve_by_search(
        self, citation: RawCitation, *, relaxed: bool, database: str = "Crossref"
    ) -> Resolution:
        """Run one matching pass, returning an unresolved result if nothing clears it."""
        threshold = RELAXED_MATCH_THRESHOLD if relaxed else self._threshold
        if database == "OpenAlex":
            # OpenAlex searches title, abstract and full text, not the byline, and
            # treats every word as required. Authors and a year in the query would
            # therefore filter out the right record; the title alone finds it.
            terms = " ".join(citation.title.split()) or normalize_text(
                citation.raw_reference_text
            )[:400]
        else:
            terms = self._query_terms(citation, relaxed=relaxed)
        if database == "OpenAlex":
            candidates = self._openalex_search(terms)
        else:
            candidates = self._crossref_candidates(terms, relaxed=relaxed)
        ranked, conflicts = self._rank(citation, candidates, relaxed=relaxed)
        if not ranked:
            if conflicts:
                years = sorted({str(c) for c in conflicts})
                return Resolution(
                    confidence=0.0,
                    note=(
                        "Every candidate has the wrong publication year "
                        f"(record years: {', '.join(years)}, citation "
                        f"says {citation.year}). No link is shown because an "
                        "unverified link is worse than none."
                    ),
                )
            return Resolution(
                confidence=0.0,
                note=f"{database} returned no candidates.",
            )

        best_score, best_fields, best_item = ranked[0]
        if best_score < threshold:
            return Resolution(
                confidence=round(best_score, 4),
                matched_fields=best_fields,
                note=(f"No candidate cleared the confidence threshold ({threshold:.2f})."),
            )

        rivals = [
            candidate
            for score, _fields, candidate in ranked[1:]
            if score >= best_score - AMBIGUITY_DELTA
        ]
        rival_dois = {normalize_doi(str(candidate.get("DOI") or "")) for candidate in rivals}
        best_doi = normalize_doi(str(best_item.get("DOI") or ""))
        if rival_dois - {best_doi}:
            return Resolution(
                confidence=round(best_score, 4),
                matched_fields=best_fields,
                note=(
                    f"{len(rival_dois) + 1} different records score equally well "
                    "and disagree on the DOI, so none of them can be trusted. "
                    "Look this one up by hand."
                ),
            )

        found_doi = normalize_doi(str(best_item.get("DOI") or ""))
        if database == "OpenAlex":
            resolved_via = "openalex-bibliographic"
        elif relaxed:
            resolved_via = "crossref-bibliographic-relaxed"
        else:
            resolved_via = "crossref-bibliographic"
        resolution = Resolution(
            doi=found_doi,
            doi_url=f"https://doi.org/{found_doi}" if found_doi else "",
            landing_url=str(best_item.get("URL") or ""),
            oa_pdf_url="",
            confidence=round(best_score, 4),
            matched_fields=best_fields,
            resolved_via=resolved_via,
            database=database,
            method="bibliographic",
            terms=terms,
            reference_type=reference_type_of(best_item),
            **_record_of(best_item),
        )

        # A record from the wrong venue is not the cited work, however well its title
        # and authors line up. Keep the link, since this is still the closest record
        # available, but demote it to a guess and name the mismatch so the weakened
        # claim is visible rather than silent.
        record_venue = resolution.record_venue
        if citation.venue and venue_conflict(citation.venue, record_venue):
            resolution.confidence = round(best_score * VENUE_CONFLICT_DISCOUNT, 4)
            resolution.is_guess = True
            resolution.note = (
                f"This is the closest record {database} has, but it is published in "
                f"{record_venue or 'an unnamed venue'}, and your reference list says "
                f"{citation.venue}. It is probably a different work, so treat this "
                "as a guess and check it by hand."
            )

        if database == "Crossref":
            self._enrich_from_openalex(resolution)
        return resolution

    def resolve_openalex(self, citation: RawCitation) -> Resolution:
        """Search OpenAlex alone, for book references OpenLibrary could not link.

        Cached separately from `resolve`, because a book goes through OpenLibrary and
        a Crossref pass before this one; reusing the answer avoids asking twice.
        """
        key = f"openalex:{citation_key(citation)}"
        if key in self._cache:
            return self._cache[key]
        resolution = self._resolve_by_search(citation, relaxed=False, database="OpenAlex")
        self._cache[key] = resolution
        return resolution

    def _resolve_uncached(self, citation: RawCitation) -> Resolution:
        doi = normalize_doi(citation.doi) or normalize_doi(citation.raw_reference_text)
        if doi:
            resolution = self._resolve_printed_doi(citation, doi)
            if resolution is not None and resolution.linked:
                return resolution
            # The printed DOI could not be confirmed, either because Crossref does
            # not hold it or because the record it holds is a different work. A
            # search can still find the right paper, so fall through to one rather
            # than reporting the citation as unresolvable.
            failure = resolution
        else:
            failure = None

        strict = self._resolve_by_search(citation, relaxed=False)
        if strict.linked:
            return strict

        openalex = self.resolve_openalex(citation)
        if openalex.linked:
            return openalex

        relaxed = self._resolve_by_search(citation, relaxed=True)
        if relaxed.linked:
            relaxed.is_guess = True
            relaxed.note = _guess_note(citation, relaxed)
            return relaxed

        if failure is not None and failure.note:
            return failure
        return strict

    def _resolve_printed_doi(self, citation: RawCitation, doi: str) -> Resolution | None:
        """Resolve a DOI printed in the PDF, but only after checking what it points at.

        A DOI in a reference list is usually right, but not always. Reference lists
        carry mistyped DOIs, and a mistyped or copied DOI can resolve perfectly
        well to a paper by other authors on a related subject. Reporting that as a
        verified match at full confidence is worse than reporting nothing, so the
        record is compared with the citation first.
        """
        _, item = self._resolve_by_doi(doi)
        database = "Crossref"
        if item is None:
            work = self._openalex_by_doi(doi)
            if work is not None:
                item = _openalex_candidate(work)
                database = "OpenAlex"
        if item is None:
            return Resolution(
                note=(
                    f"The reference list prints DOI {doi}, but neither Crossref nor "
                    "OpenAlex has a record under it. No link is shown for a DOI that "
                    "does not resolve."
                ),
            )

        item_type = str(item.get("type") or "")
        if item_type in NON_WORK_TYPES:
            return Resolution(
                note=(
                    f"The reference list prints DOI {doi}, but {database} classifies it "
                    f"as a {item_type}, not a citable work. This is usually a stray "
                    "identifier rather than the paper that was cited."
                ),
            )

        score, fields = score_match(
            citation,
            _first(item.get("title")),
            _crossref_authors(item),
            _crossref_year(item),
        )

        if score < PRINTED_DOI_MIN_SCORE:
            return Resolution(
                confidence=round(score, 4),
                matched_fields=fields,
                note=(
                    f"The reference list prints DOI {doi}, but that DOI belongs to a "
                    f"different work: {_first(item.get('title')) or 'a record with no title'}"
                    f" in {_first(item.get('container-title')) or 'an unnamed venue'}. "
                    "It is not linked, because the printed DOI is wrong."
                ),
            )

        found_doi = normalize_doi(str(item.get("DOI") or "")) or doi
        resolution = Resolution(
            doi=found_doi,
            doi_url=f"https://doi.org/{found_doi}" if found_doi else "",
            landing_url=str(item.get("URL") or ""),
            confidence=round(score, 4),
            matched_fields=[*fields, "doi"],
            resolved_via=f"{database.lower()}-doi",
            database=database,
            method="doi",
            terms=doi,
            reference_type=reference_type_of(item),
            **_record_of(item),
        )
        if database == "Crossref":
            self._enrich_from_openalex(resolution)
        return resolution
