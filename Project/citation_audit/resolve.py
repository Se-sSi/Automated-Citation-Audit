"""Turning a citation into a verified, downloadable link.

The model only reads references. This module finds the links, using Crossref as
the primary source and OpenAlex as an optional pass for open-access PDFs.
"""

from __future__ import annotations

import difflib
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
POLITE_POOL_INTERVAL = 0.34
MAX_BACKOFF_SECONDS = 30.0
USER_AGENT = "AutomatedCitationAudit/1.0 (student project)"

# Second pass, used only when the strict pass finds nothing good enough. Reference
# lists are often mistyped, so a second, deliberately forgiving attempt finds papers
# the strict pass rejects. Anything it produces is reported as a guess, never as a
# verified match.
RELAXED_MATCH_THRESHOLD = 0.55
RELAXED_MAX_CANDIDATES = 10
RELAXED_YEAR_CONFLICT_GAP = 8

_DOI_PATTERN = re.compile(r"10\.\d{4,9}/[^\s\"'<>,;]+", re.IGNORECASE)
_NON_WORD_PATTERN = re.compile(r"[^a-z0-9\s]+")
_WHITESPACE_PATTERN = re.compile(r"\s+")

TITLE_WEIGHT = 0.6
AUTHOR_WEIGHT = 0.25
YEAR_WEIGHT = 0.15

# Years of disagreement tolerated before two records are treated as different
# works. One year of slack covers preprint-versus-publication dates.
YEAR_CONFLICT_GAP = 2

# Two candidates within this score of each other are treated as a tie. A tie
# between different DOIs means the evidence cannot identify one work.
AMBIGUITY_DELTA = 0.02


def normalize_text(value: str) -> str:
    """Lowercase, strip accents and punctuation, and collapse whitespace."""
    if not value:
        return ""
    from .pdf_text import strip_accents

    folded = strip_accents(value).lower()
    cleaned = _NON_WORD_PATTERN.sub(" ", folded)
    return _WHITESPACE_PATTERN.sub(" ", cleaned).strip()


def normalize_doi(value: str) -> str:
    """Pull a bare DOI out of arbitrary text, or return an empty string."""
    if not value:
        return ""
    match = _DOI_PATTERN.search(value)
    if not match:
        return ""
    doi = match.group(0).rstrip(".,;)")
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:", "doi "):
        if doi.lower().startswith(prefix):
            doi = doi[len(prefix) :]
    return doi.strip().lower()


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


def _first(value: Any) -> str:
    if isinstance(value, list) and value:
        head = value[0]
        return head if isinstance(head, str) else ""
    return value if isinstance(value, str) else ""


def _crossref_authors(item: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for author in item.get("author") or []:
        if not isinstance(author, dict):
            continue
        name = " ".join(
            part for part in (author.get("given"), author.get("family")) if isinstance(part, str)
        ).strip()
        if name:
            names.append(name)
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


def _openalex_authors(item: dict[str, Any]) -> list[str]:
    names: list[str] = []
    authorship = item.get("authorships")
    if isinstance(authorship, list):
        for entry in authorship:
            if isinstance(entry, dict):
                author = entry.get("author")
                if isinstance(author, dict) and isinstance(author.get("display_name"), str):
                    names.append(author["display_name"])
    return names


def _openalex_year(item: dict[str, Any]) -> int | None:
    value = item.get("publication_year")
    return value if isinstance(value, int) else None


class CrossrefResolver:
    """Resolve citations through Crossref, with an optional OpenAlex pass."""

    def __init__(
        self,
        *,
        mailto: str | None = None,
        openalex_api_key: str | None = None,
        threshold: float = DEFAULT_MATCH_THRESHOLD,
        timeout: float = 20.0,
        max_candidates: int = 3,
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

    def _candidates(self, citation: RawCitation, *, relaxed: bool = False) -> list[dict[str, Any]]:
        parts = [citation.title, " ".join(citation.authors[:3]), citation.venue]
        if not relaxed:
            # A year the citation got wrong actively pushes the right record down
            # Crossref's ranking, so only the strict pass sends one.
            parts.append(str(citation.year or ""))
        query = " ".join(part for part in parts if part).strip()
        if not query:
            query = normalize_text(citation.raw_reference_text)[:400]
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
        self, citation: RawCitation, *, relaxed: bool = False
    ) -> tuple[list[tuple[float, list[str], dict[str, Any]]], set[int | None]]:
        """Score every candidate, best first, plus the years that were rejected.

        Duplicates of the same work are collapsed by DOI so that a record
        repeated in the response cannot look like a rival.
        """
        best_by_doi: dict[str, tuple[float, list[str], dict[str, Any]]] = {}
        without_doi: list[tuple[float, list[str], dict[str, Any]]] = []
        conflict_years: set[int | None] = set()
        gap = RELAXED_YEAR_CONFLICT_GAP if relaxed else YEAR_CONFLICT_GAP

        for candidate in self._candidates(citation, relaxed=relaxed):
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

    def _resolve_by_search(self, citation: RawCitation, *, relaxed: bool) -> Resolution:
        """Run one matching pass, returning an unresolved result if nothing clears it."""
        threshold = RELAXED_MATCH_THRESHOLD if relaxed else self._threshold
        ranked, conflicts = self._rank(citation, relaxed=relaxed)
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
                note="Crossref returned no candidates.",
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
        resolution = Resolution(
            doi=found_doi,
            doi_url=f"https://doi.org/{found_doi}" if found_doi else "",
            landing_url=str(best_item.get("URL") or ""),
            oa_pdf_url="",
            confidence=round(best_score, 4),
            matched_fields=best_fields,
            resolved_via=(
                "crossref-bibliographic-relaxed" if relaxed else "crossref-bibliographic"
            ),
        )
        self._enrich_from_openalex(resolution)
        return resolution

    def _resolve_uncached(self, citation: RawCitation) -> Resolution:
        doi = normalize_doi(citation.doi)
        if doi:
            _, item = self._resolve_by_doi(doi)
            if item is None:
                return Resolution(note="DOI not found in Crossref.")
            found_doi = normalize_doi(str(item.get("DOI") or ""))
            resolution = Resolution(
                doi=found_doi,
                doi_url=f"https://doi.org/{found_doi}" if found_doi else "",
                landing_url=str(item.get("URL") or ""),
                confidence=1.0,
                matched_fields=["doi"],
                resolved_via="crossref-doi",
            )
            self._enrich_from_openalex(resolution)
            return resolution

        strict = self._resolve_by_search(citation, relaxed=False)
        if strict.linked:
            return strict

        relaxed = self._resolve_by_search(citation, relaxed=True)
        if relaxed.linked:
            relaxed.is_guess = True
            relaxed.note = _guess_note(citation, relaxed)
            return relaxed

        return strict
