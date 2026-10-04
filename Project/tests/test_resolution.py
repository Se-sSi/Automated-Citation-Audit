"""Direct tests for the pure logic behind deduplication and link confidence."""

from __future__ import annotations

import pytest

from citation_audit.models import RawCitation
from citation_audit.pdf_text import Page, chunk_pages, estimate_tokens
from citation_audit.pipeline import merge_citations
from citation_audit.resolve import (
    author_overlap,
    citation_key,
    normalize_doi,
    normalize_text,
    score_match,
    title_similarity,
    year_agreement,
)


class TestNormalizeText:
    def test_lowercases_and_collapses_whitespace(self) -> None:
        assert normalize_text("  The   FIRST   Paper ") == "the first paper"

    def test_strips_punctuation(self) -> None:
        assert normalize_text("Attention-Is-All-You-Need!") == "attention is all you need"

    def test_strips_accents(self) -> None:
        assert normalize_text("Ångström") == "angstrom"

    def test_empty_input(self) -> None:
        assert normalize_text("") == ""


class TestNormalizeDoi:
    def test_plain_doi(self) -> None:
        assert normalize_doi("10.1234/ABC.def") == "10.1234/abc.def"

    def test_doi_embedded_in_a_reference(self) -> None:
        text = "A. Author, A Paper, 2019, https://doi.org/10.1234/First"
        assert normalize_doi(text) == "10.1234/first"

    def test_doi_prefix_is_stripped(self) -> None:
        assert normalize_doi("doi:10.5555/xyz") == "10.5555/xyz"

    def test_trailing_punctuation_is_trimmed(self) -> None:
        assert normalize_doi("10.1234/abc.") == "10.1234/abc"

    def test_no_doi_present(self) -> None:
        assert normalize_doi("no identifier here") == ""


class TestCitationKey:
    def test_same_doi_different_formatting_gives_one_key(self) -> None:
        left = RawCitation(doi="10.1234/First")
        right = RawCitation(doi="https://doi.org/10.1234/first")
        assert citation_key(left) == citation_key(right)

    def test_same_title_and_year_gives_one_key(self) -> None:
        left = RawCitation(title="The First Paper On Things", year=2019)
        right = RawCitation(title="the first paper on things!", year=2019)
        assert citation_key(left) == citation_key(right)

    def test_different_years_give_different_keys(self) -> None:
        left = RawCitation(title="Same Title", year=2019)
        right = RawCitation(title="Same Title", year=2020)
        assert citation_key(left) != citation_key(right)

    def test_doi_wins_over_title(self) -> None:
        assert citation_key(RawCitation(title="Anything", doi="10.1234/x")) == "doi:10.1234/x"

    def test_falls_back_to_raw_text_when_nothing_else(self) -> None:
        citation = RawCitation(raw_reference_text="see appendix B")
        assert citation_key(citation).startswith("raw:")


class TestScoring:
    def test_identical_titles_score_high(self) -> None:
        assert title_similarity("Deep Learning", "Deep Learning") == pytest.approx(1.0)

    def test_accents_and_case_do_not_reduce_similarity(self) -> None:
        assert title_similarity("Über den Bergen", "Uber den Bergen") == pytest.approx(1.0)

    def test_unrelated_titles_score_low(self) -> None:
        assert title_similarity("Deep Learning", "Soil Chemistry") < 0.4

    def test_empty_title_scores_zero(self) -> None:
        assert title_similarity("", "Deep Learning") == 0.0

    def test_author_overlap_is_a_fraction(self) -> None:
        assert author_overlap(["Smith", "Jones"], ["Smith", "Jones"]) == pytest.approx(1.0)
        assert author_overlap(["Smith", "Jones"], ["Smith"]) == pytest.approx(0.5)
        assert author_overlap(["Smith"], ["Brown"]) == 0.0

    def test_author_overlap_matches_surname_inside_a_full_name(self) -> None:
        assert author_overlap(["Smith"], ["Jane Smith"]) == pytest.approx(1.0)

    def test_author_overlap_without_wanted_authors(self) -> None:
        assert author_overlap([], ["Smith"]) == 0.0

    def test_exact_year_agrees(self) -> None:
        assert year_agreement(2019, 2019) == pytest.approx(1.0)

    def test_adjacent_year_partially_agrees(self) -> None:
        assert year_agreement(2019, 2020) == pytest.approx(0.6)

    def test_distant_year_disagrees(self) -> None:
        assert year_agreement(2019, 1998) == 0.0

    def test_unknown_year_does_not_agree(self) -> None:
        assert year_agreement(None, 2019) == 0.0

    def test_a_good_match_clears_the_default_threshold(self) -> None:
        citation = RawCitation(
            title="Attention Is All You Need",
            authors=["Vaswani", "Shazeer"],
            year=2017,
        )
        score, fields = score_match(
            citation,
            "Attention is all you need",
            ["Ashish Vaswani", "Noam Shazeer"],
            2017,
        )
        assert score >= 0.75
        assert "title" in fields and "authors" in fields and "year" in fields

    def test_a_wrong_work_is_rejected(self) -> None:
        citation = RawCitation(
            title="Attention Is All You Need",
            authors=["Vaswani"],
            year=2017,
        )
        score, _ = score_match(
            citation, "Soil Structure in Coastal Clays", ["Miller"], 1994
        )
        assert score < 0.75

    def test_matched_fields_only_list_what_agreed(self) -> None:
        citation = RawCitation(title="Deep Learning", authors=["Krizhevsky"], year=2012)
        _, fields = score_match(citation, "Convolutional Neural Networks", [], 2012)
        assert "authors" not in fields


class TestChunking:
    def test_small_document_is_one_chunk(self) -> None:
        pages = [Page(number=n, text="word " * 50) for n in range(1, 4)]
        assert len(chunk_pages(pages, 10_000)) == 1

    def test_large_document_splits(self) -> None:
        pages = [Page(number=n, text="word " * 200) for n in range(1, 11)]
        groups = chunk_pages(pages, 500)
        assert len(groups) > 1

    def test_chunks_preserve_page_order(self) -> None:
        pages = [Page(number=n, text="word " * 200) for n in range(1, 11)]
        groups = chunk_pages(pages, 500)
        flattened = [page.number for group in groups for page in group]
        assert flattened == list(range(1, 11))

    def test_no_page_is_ever_dropped(self) -> None:
        pages = [Page(number=n, text="word " * 200) for n in range(1, 11)]
        groups = chunk_pages(pages, 500)
        assert sum(len(group) for group in groups) == 10

    def test_an_oversized_page_is_kept_whole(self) -> None:
        huge = Page(number=1, text="word " * 5_000)
        groups = chunk_pages([huge], 10)
        assert groups == [[huge]]

    def test_empty_document(self) -> None:
        assert chunk_pages([], 1000) == []


class TestTokenEstimate:
    def test_counts_scale_with_length(self) -> None:
        assert estimate_tokens("word " * 100) > estimate_tokens("word " * 10)

    def test_empty_text(self) -> None:
        assert estimate_tokens("") == 0


class TestMergeCitations:
    def test_duplicates_fold_into_one(self) -> None:
        left = RawCitation(title="Deep Learning", year=2017, cited_on_pages=[3])
        right = RawCitation(title="deep learning", year=2017, cited_on_pages=[9])
        merged = merge_citations([[left], [right]])
        assert len(merged) == 1
        assert merged[0].cited_on_pages == [3, 9]

    def test_distinct_citations_are_all_kept(self) -> None:
        merged = merge_citations(
            [[RawCitation(title="A Paper")], [RawCitation(title="Another Paper")]]
        )
        assert len(merged) == 2

    def test_merge_backfills_missing_fields(self) -> None:
        thin = RawCitation(title="A Paper", doi="", venue="")
        rich = RawCitation(title="A Paper", doi="10.1/x", venue="Nature")
        merged = merge_citations([[thin], [rich]])
        assert merged[0].doi == "10.1/x"
        assert merged[0].venue == "Nature"

    def test_merge_unions_authors(self) -> None:
        left = RawCitation(title="A Paper", authors=["Smith"])
        right = RawCitation(title="A Paper", authors=["Smith", "Jones"])
        merged = merge_citations([[left], [right]])
        assert merged[0].authors == ["Smith", "Jones"]

    def test_order_of_first_appearance_is_kept(self) -> None:
        first = RawCitation(title="First Paper")
        second = RawCitation(title="Second Paper")
        merged = merge_citations([[first, second], [first]])
        assert [c.title for c in merged] == ["First Paper", "Second Paper"]