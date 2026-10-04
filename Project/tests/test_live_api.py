"""Live tests against real APIs.

These are excluded from the default run. Run them explicitly with:

    pytest -m network

They skip when credentials are absent, but they never fail silently: a run where
every live test skipped is reported as a skip, not as a pass.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from citation_audit.models import RawCitation
from citation_audit.resolve import CrossrefResolver


def _key_env(name: str) -> str | None:
    value = os.environ.get(name)
    return value.strip() if value and value.strip() else None


@pytest.fixture
def resolver() -> CrossrefResolver:
    return CrossrefResolver(
        mailto=_key_env("CITATION_AUDIT_MAILTO"),
        openalex_api_key=_key_env("OPENALEX_API_KEY"),
        min_interval=0.34,
    )


@pytest.mark.network
def test_resolves_a_known_doi(resolver: CrossrefResolver) -> None:
    resolution = resolver.resolve(
        RawCitation(
            title="Deep Residual Learning for Image Recognition",
            authors=["Kaiming He"],
            year=2016,
            doi="10.1109/CVPR.2016.90",
        )
    )

    assert resolution.doi == "10.1109/cvpr.2016.90"
    assert resolution.doi_url == "https://doi.org/10.1109/cvpr.2016.90"
    assert resolution.resolved_via == "crossref-doi"
    assert resolution.confidence == 1.0


@pytest.mark.network
def test_resolves_by_bibliographic_search(resolver: CrossrefResolver) -> None:
    resolution = resolver.resolve(
        RawCitation(
            title="Attention is all you need",
            authors=["Ashish Vaswani", "Noam Shazeer"],
            year=2017,
            venue="Advances in Neural Information Processing Systems",
        )
    )

    assert resolution.doi, "expected Crossref to return a DOI for a well-known paper"
    assert resolution.confidence >= 0.75
    assert resolution.resolved_via == "crossref-bibliographic"


@pytest.mark.network
def test_rejects_an_unrelated_match(resolver: CrossrefResolver) -> None:
    resolution = resolver.resolve(
        RawCitation(
            title="Zzzz Nonexistent Qqqq Title Xyzzy Plugh",
            authors=["Qqqq Plugh"],
            year=1234,
        )
    )

    assert resolution.doi == ""
    assert resolution.confidence < 0.75


@pytest.mark.network
def test_repeated_lookups_do_not_hit_the_network_again() -> None:
    import requests

    class CountingSession(requests.Session):
        def __init__(self) -> None:
            super().__init__()
            self.gets = 0

        def get(self, url, **kwargs):  # type: ignore[override]
            self.gets += 1
            return super().get(url, **kwargs)

    session = CountingSession()
    resolver = CrossrefResolver(session=session, min_interval=0.0)
    citation = RawCitation(
        title="Deep Residual Learning for Image Recognition",
        year=2016,
        doi="10.1109/CVPR.2016.90",
    )

    first = resolver.resolve(citation)
    after_first = session.gets
    second = resolver.resolve(citation)

    assert first == second
    assert session.gets == after_first, "a repeated lookup must be served from cache"


@pytest.mark.network
@pytest.mark.skipif(
    _key_env("OPENAI_API_KEY") is None, reason="OPENAI_API_KEY is not set"
)
def test_live_model_extraction(short_pdf: Path) -> None:
    from citation_audit import audit_pdf
    from citation_audit.llm_client import OpenAIChatBackend

    key = os.environ["OPENAI_API_KEY"]
    backend = OpenAIChatBackend(key, "gpt-4o-mini")

    report = audit_pdf(
        short_pdf,
        "List every reference cited in this document.",
        key,
        chat=backend,
        resolver=CrossrefResolver(mailto=_key_env("CITATION_AUDIT_MAILTO")),
    )

    text = report.read_text(encoding="utf-8")
    assert "References:" in text