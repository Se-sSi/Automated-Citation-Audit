"""Rendering resolved citations into the plain-text report."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from .model_router import ModelSwitch
from .models import ResolvedCitation

RULE = "=" * 78
THIN_RULE = "-" * 78


def _page_span(pages: list[int]) -> str:
    if not pages:
        return "unknown"
    unique = sorted(set(pages))
    if len(unique) == 1:
        return f"p. {unique[0]}"
    contiguous = unique[-1] - unique[0] == len(unique) - 1
    if contiguous:
        return f"pp. {unique[0]}-{unique[-1]}"
    return "pp. " + ", ".join(str(page) for page in unique)


def _clean(value: str) -> str:
    return " ".join(value.split())


def _authors(raw: Any, limit: int = 6) -> str:
    names = [_clean(name) for name in raw.authors if _clean(name)]
    if not names:
        return "unknown"
    if len(names) <= limit:
        return ", ".join(names)
    return ", ".join(names[:limit]) + f", +{len(names) - limit} more"


def _line(label: str, value: str) -> str:
    return f"  {label:<12}{value}"


def render_report(
    citations: list[ResolvedCitation],
    *,
    source_pdf: str,
    model: str,
    page_count: int,
    pages_processed: int,
    chunk_count: int,
    empty_pages: int,
    generated_at: datetime | None = None,
    model_plan: str = "",
    models_used: Sequence[str] = (),
    model_switches: Sequence[ModelSwitch] = (),
) -> str:
    """Build the full report text."""
    stamp = (generated_at or datetime.now(UTC)).strftime("%Y-%m-%d %H:%M UTC")
    verified = [c for c in citations if c.verified]
    unresolved = [c for c in citations if not c.verified]
    guessed = [c for c in verified if c.resolution.is_guess]

    lines: list[str] = []
    lines.append(RULE)
    lines.append("PDF CITATION AUDIT")
    lines.append(RULE)
    lines.append(_line("Source PDF:", source_pdf))
    lines.append(_line("Model:", model))
    if len(models_used) > 1:
        lines.append(_line("", f"then {' then '.join(models_used[1:])}"))
    lines.append(_line("Generated:", stamp))
    lines.append(_line("Pages:", f"{pages_processed} of {page_count} read"))
    if empty_pages:
        lines.append(_line("Blank pages:", f"{empty_pages} yielded no text"))
    lines.append(_line("Chunks:", f"{chunk_count} model request(s)"))
    lines.append(
        _line(
            "References:",
            f"{len(citations)} found, {len(verified)} resolved, "
            f"{len(unresolved)} unresolved",
        )
    )
    if guessed:
        lines.append(
            _line(
                "Guesses:",
                f"{len(guessed)} of the resolved ones are a GUESS, not a verified "
                "match (see GUESSED MATCHES below)",
            )
        )
    if chunk_count > 1:
        lines.append("")
        lines.append(
            "NOTE: This document was split into several chunks because it exceeded the token"
        )
        lines.append(
            "      budget. References spanning a chunk boundary may have been missed."
        )
    if model_switches:
        lines.append("")
        lines.append(f"MODEL SWITCHES ({len(model_switches)})")
        lines.append(THIN_RULE)
        lines.append(
            "The model configured first ran out of capacity during this run, so a"
        )
        lines.append(
            "lower-priority model answered instead. Different models notice different"
        )
        lines.append("things, so check the result against the PDF.")
        lines.append("")
        if model_plan:
            lines.append(_line("Priority:", model_plan))
            lines.append("")
        for switch in model_switches:
            lines.append(_line("Switched:", f"{switch.from_label} -> {switch.to_label}"))
            lines.append(_line("Reason:", _clean(switch.reason)))
    lines.append("")

    if not citations:
        lines.append("No references were found in this document.")
        lines.append("")
        return "\n".join(lines)

    lines.append("SUMMARY")
    lines.append(THIN_RULE)
    lines.append(f"{'#':<5}{'Match':<9}{'Year':<7}{'Title'}")
    for item in citations:
        resolution = item.resolution
        if not item.verified:
            mark = "NO"
        elif resolution.is_guess:
            mark = "GUESS"
        else:
            mark = "yes"
        title = _clean(item.raw.title) or _clean(item.raw.raw_reference_text)[:60]
        title = title[:58] if len(title) > 58 else title
        lines.append(f"{item.label:<5}{mark:<9}{item.raw.year or '?'!s:<7}{title}")
    lines.append("")

    lines.append(
        "# is the number printed in the PDF's reference list, kept as printed."
    )
    lines.append("Match column: yes = verified, GUESS = best effort, NO = not found.")
    lines.append("")

    lines.append(f"RESOLVED REFERENCES ({len(verified)})")
    lines.append(RULE)
    if not verified:
        lines.append("None.")
        lines.append("")
    for item in verified:
        raw = item.raw
        resolution = item.resolution
        lines.append(f"[{item.label}] {_clean(raw.title) or '(untitled)'}")
        lines.append(THIN_RULE)
        lines.append(_line("Authors:", _authors(raw)))
        lines.append(_line("Year:", str(raw.year or "unknown")))
        if _clean(raw.venue):
            lines.append(_line("Venue:", _clean(raw.venue)))
        if resolution.doi:
            lines.append(_line("DOI:", f"{resolution.doi}  ({resolution.doi_url})"))
        if resolution.isbn:
            lines.append(_line("ISBN:", resolution.isbn))
        if resolution.oa_pdf_url:
            lines.append(_line("PDF:", resolution.oa_pdf_url))
        if resolution.landing_url:
            lines.append(_line("Landing:", resolution.landing_url))
        lines.append(
            _line(
                "Confidence:",
                f"{resolution.confidence:.2f}  (matched on "
                f"{', '.join(resolution.matched_fields) or 'n/a'}"
                f"; via {resolution.resolved_via})",
            )
        )
        if resolution.is_guess:
            lines.append(_line("Match:", "GUESS - not a verified match, see the note"))
        lines.append(_line("Cited on:", _page_span(raw.cited_on_pages)))
        if resolution.note:
            lines.append(_line("Note:", resolution.note))
        if _clean(raw.raw_reference_text):
            lines.append(_line("As printed:", _clean(raw.raw_reference_text)))
        lines.append("")

    if guessed:
        lines.append(f"GUESSED MATCHES ({len(guessed)})")
        lines.append(RULE)
        lines.append(
            "These were matched by a deliberately forgiving second pass, because the"
        )
        lines.append(
            "strict pass rejected them. Each one is our best guess at the paper the"
        )
        lines.append(
            "author meant, NOT a confirmed match. Verify the title, authors and year"
        )
        lines.append("yourself before you rely on the link.")
        lines.append("")
        for item in guessed:
            resolution = item.resolution
            title = _clean(item.raw.title) or "(untitled)"
            lines.append(f"[{item.label}] {title}")
            if resolution.doi:
                lines.append(_line("", f"guessed DOI: {resolution.doi}"))
                lines.append(_line("", f"link: {resolution.doi_url}"))
            elif resolution.isbn:
                lines.append(_line("", f"guessed ISBN: {resolution.isbn}"))
                lines.append(_line("", f"link: {resolution.landing_url}"))
            else:
                lines.append(_line("", "no link"))
            lines.append(_line("", f"confidence: {resolution.confidence:.2f}"))
            lines.append(_line("", f"why: {resolution.note}"))
            lines.append("")

    lines.append(f"UNRESOLVED REFERENCES ({len(unresolved)})")
    lines.append(RULE)
    lines.append(
        "These could not be matched to a record with enough confidence. No link is"
    )
    lines.append("shown because an unverified link is worse than none. Look them up by hand.")
    lines.append("")
    if not unresolved:
        lines.append("None. Every reference was resolved.")
        lines.append("")
    for item in unresolved:
        raw = item.raw
        title = _clean(raw.title) or "(no title found)"
        lines.append(f"[{item.label}] {title}")
        lines.append(_line("", f"authors: {_authors(raw)}"))
        lines.append(_line("", f"year: {raw.year or 'unknown'}"))
        best = item.resolution.confidence
        detail = f"best match scored {best:.2f}"
        if item.resolution.matched_fields:
            detail += f", agreed on {', '.join(item.resolution.matched_fields)}"
        lines.append(_line("", detail))
        if item.resolution.note:
            lines.append(_line("", f"reason: {_clean(item.resolution.note)}"))
        lines.append(_line("", f"pages {_page_span(raw.cited_on_pages)}"))
        if _clean(raw.raw_reference_text):
            lines.append(_line("", f"as printed: {_clean(raw.raw_reference_text)}"))
        lines.append("")

    return "\n".join(lines)