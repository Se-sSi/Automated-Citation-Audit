"""End-to-end tests through the one public seam, with no network and no API key."""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import pytest
from conftest import FakeChat, FakeResolver, resolved_doi

from citation_audit import audit_pdf
from citation_audit.errors import ModelRequestError, OutputError, PdfExtractionError
from citation_audit.models import RawCitation
from citation_audit.resolve import citation_key


def run(pdf, chat, resolver, **kwargs):
    return audit_pdf(pdf, "Find all citations.", "test-key", chat=chat, resolver=resolver, **kwargs)


def test_writes_report_beside_the_pdf(short_pdf: Path, three_citations) -> None:
    report = run(
        short_pdf,
        FakeChat([three_citations]),
        FakeResolver({citation_key(three_citations[0]): resolved_doi("10.1234/first")}),
    )

    assert report == short_pdf.with_name("paper_citations.txt")
    assert report.is_file()


def test_report_contains_the_resolved_link(short_pdf: Path, three_citations) -> None:
    report = run(
        short_pdf,
        FakeChat([three_citations]),
        FakeResolver({citation_key(three_citations[0]): resolved_doi("10.1234/first")}),
    )

    text = report.read_text(encoding="utf-8")
    assert "https://doi.org/10.1234/first" in text
    assert "The First Paper On Things" in text


def test_unresolved_citations_are_separated_from_resolved_ones(
    short_pdf: Path, three_citations
) -> None:
    report = run(
        short_pdf,
        FakeChat([three_citations]),
        FakeResolver({citation_key(three_citations[0]): resolved_doi("10.1234/first")}),
    )

    text = report.read_text(encoding="utf-8")
    assert "RESOLVED REFERENCES (1)" in text
    assert "UNRESOLVED REFERENCES (2)" in text

    resolved_block = text.split("RESOLVED REFERENCES (1)")[1].split("UNRESOLVED")[0]
    assert "Second Study" not in resolved_block
    assert "https://doi.org/10.1234/first" in resolved_block


def test_no_link_is_shown_for_an_unresolved_citation(
    short_pdf: Path, three_citations
) -> None:
    report = run(short_pdf, FakeChat([three_citations]), FakeResolver())

    unresolved_block = report.read_text(encoding="utf-8").split("UNRESOLVED REFERENCES")[1]
    assert "https://doi.org" not in unresolved_block


def test_header_reports_the_counts(short_pdf: Path, three_citations) -> None:
    report = run(
        short_pdf,
        FakeChat([three_citations]),
        FakeResolver({citation_key(three_citations[0]): resolved_doi("10.1234/first")}),
    )

    text = report.read_text(encoding="utf-8")
    assert "3 found, 1 resolved, 2 unresolved" in text


def test_no_two_rules_are_stacked_on_each_other(short_pdf: Path, three_citations) -> None:
    report = run(
        short_pdf,
        FakeChat([three_citations]),
        FakeResolver({citation_key(three_citations[0]): resolved_doi("10.1234/first")}),
    )

    lines = report.read_text(encoding="utf-8").splitlines()
    stacked = [
        (number, first)
        for number, (first, second) in enumerate(pairwise(lines), start=1)
        if first and second and set(first) == set(second) == {"="}
    ]

    assert not stacked, f"duplicate separator rules before lines: {stacked}"


def test_document_text_and_prompt_reach_the_model(short_pdf: Path, three_citations) -> None:
    chat = FakeChat([three_citations])

    run(short_pdf, chat, FakeResolver())

    sent = chat.calls[0]["user"]
    assert "Find all citations." in sent
    assert "A Study of Citation Practices" in sent
    assert "[[page 1]]" in sent


def test_duplicate_citations_from_several_chunks_merge(
    long_pdf: Path, three_citations
) -> None:
    repeated = RawCitation(
        title="The First Paper On Things",
        authors=["A. Author"],
        year=2019,
        doi="10.1234/first",
        cited_on_pages=[9],
    )
    resolver = FakeResolver({citation_key(three_citations[0]): resolved_doi("10.1234/first")})

    report = audit_pdf(
        long_pdf,
        "Find all citations.",
        "test-key",
        chat=FakeChat([three_citations, [repeated]]),
        resolver=resolver,
        token_budget=400,
    )

    text = report.read_text(encoding="utf-8")
    assert "3 found, 1 resolved, 2 unresolved" in text
    assert text.count("RESOLVED REFERENCES (1)") == 1


def test_merged_duplicate_keeps_pages_from_both_chunks(
    long_pdf: Path, three_citations
) -> None:
    merged = RawCitation(
        title="The First Paper On Things",
        authors=["A. Author"],
        year=2019,
        doi="10.1234/first",
        cited_on_pages=[9],
    )
    resolver = FakeResolver({citation_key(three_citations[0]): resolved_doi("10.1234/first")})

    report = audit_pdf(
        long_pdf,
        "Find all citations.",
        "test-key",
        chat=FakeChat([three_citations, [merged]]),
        resolver=resolver,
        token_budget=400,
    )

    assert "pp. 1, 3, 9" in report.read_text(encoding="utf-8")


def test_splitting_is_recorded_in_the_report(long_pdf: Path, three_citations) -> None:
    report = audit_pdf(
        long_pdf,
        "Find all citations.",
        "test-key",
        chat=FakeChat([three_citations]),
        resolver=FakeResolver(),
        token_budget=400,
    )

    text = report.read_text(encoding="utf-8")
    assert "was split into several chunks" in text


def test_output_path_override(short_pdf: Path, three_citations, tmp_path: Path) -> None:
    target = tmp_path / "reports" / "custom.txt"

    report = run(
        short_pdf,
        FakeChat([three_citations]),
        FakeResolver(),
        output_path=target,
    )

    assert report == target
    assert target.is_file()


def test_max_pages_limits_extraction(long_pdf: Path, three_citations) -> None:
    chat = FakeChat([three_citations])

    report = audit_pdf(
        long_pdf,
        "Find all citations.",
        "test-key",
        chat=chat,
        resolver=FakeResolver(),
        max_pages=2,
        token_budget=10_000,
    )

    text = report.read_text(encoding="utf-8")
    assert "2 of 9 read" in text
    assert "[[page 3]]" not in chat.calls[0]["user"]


def test_default_prompt_is_used_when_none_is_given(
    short_pdf: Path, three_citations
) -> None:
    chat = FakeChat([three_citations])

    audit_pdf(short_pdf, "   ", "test-key", chat=chat, resolver=FakeResolver())

    assert "reference list" in chat.calls[0]["user"]


def test_each_unique_citation_is_resolved_once(short_pdf: Path, three_citations) -> None:
    resolver = FakeResolver()

    run(short_pdf, FakeChat([three_citations]), resolver)

    assert len(resolver.calls) == len(set(resolver.calls)) == 3


def test_a_reference_without_identifiers_is_still_reported(
    short_pdf: Path, three_citations
) -> None:
    vague = RawCitation(
        title="",
        authors=[],
        raw_reference_text="see the reference list for details",
        cited_on_pages=[2],
    )
    report = run(short_pdf, FakeChat([[*three_citations, vague]]), FakeResolver())

    text = report.read_text(encoding="utf-8")
    assert "4 found," in text
    assert "(no title found)" in text


def test_empty_extraction_still_produces_a_report(short_pdf: Path) -> None:
    report = run(short_pdf, FakeChat([[]]), FakeResolver())

    text = report.read_text(encoding="utf-8")
    assert "0 found, 0 resolved, 0 unresolved" in text
    assert "No references were found" in text


def test_report_is_utf8_with_accents(short_pdf: Path, three_citations) -> None:
    accented = RawCitation(
        title="Über die Höhen",
        authors=["Åsa Öberg", "J. Ñuñez"],
        year=2019,
        cited_on_pages=[1],
    )
    report = run(short_pdf, FakeChat([[accented]]), FakeResolver())

    assert "Åsa Öberg" in report.read_text(encoding="utf-8")


def test_missing_file_raises_a_clear_error(tmp_path: Path, three_citations) -> None:
    with pytest.raises(PdfExtractionError, match="No such file"):
        run(tmp_path / "absent.pdf", FakeChat([three_citations]), FakeResolver())


def test_wrong_extension_raises_a_clear_error(not_a_pdf: Path, three_citations) -> None:
    with pytest.raises(PdfExtractionError, match="Not a PDF"):
        run(not_a_pdf, FakeChat([three_citations]), FakeResolver())


def test_blank_pdf_raises_a_clear_error(empty_pdf: Path) -> None:
    with pytest.raises(ModelRequestError, match="No text could be read"):
        run(empty_pdf, FakeChat([[]]), FakeResolver())


def test_unwritable_output_raises_a_clear_error(
    short_pdf: Path, three_citations, tmp_path: Path
) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("i am a file, not a directory", encoding="utf-8")

    with pytest.raises(OutputError):
        run(
            short_pdf,
            FakeChat([three_citations]),
            FakeResolver(),
            output_path=blocker / "report.txt",
        )


def test_a_failing_resolver_does_not_abort_the_run(
    short_pdf: Path, three_citations
) -> None:
    class ExplodingResolver:
        def resolve(self, citation: RawCitation):
            raise RuntimeError("network is down")

    report = run(short_pdf, FakeChat([three_citations]), ExplodingResolver())

    text = report.read_text(encoding="utf-8")
    assert "3 found, 0 resolved, 3 unresolved" in text
    assert "Lookup failed" in text