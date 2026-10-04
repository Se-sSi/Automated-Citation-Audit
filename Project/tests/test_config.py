"""Tests for reading settings out of the environment."""

from __future__ import annotations

import pytest

from citation_audit import config
from citation_audit.errors import ConfigurationError


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Start every test from a known-empty environment."""
    for name in (*config.API_KEY_ENV_VARS, config.ENV_MODEL, config.ENV_BASE_URL):
        monkeypatch.delenv(name, raising=False)
    # The dotenv loader runs once per process, so make sure a stray .env on the
    # developer's machine cannot decide these tests.
    monkeypatch.setattr(config, "_load_dotenv_once", lambda: None)


class TestApiKey:
    def test_missing_everywhere_is_none(self) -> None:
        assert config.api_key() is None

    def test_reads_openai_key(self, monkeypatch) -> None:
        monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
        assert config.api_key() == "sk-openai"

    def test_reads_google_key_without_renaming_it(self, monkeypatch) -> None:
        monkeypatch.setenv("GEMINI_API_KEY", "google-key")
        assert config.api_key() == "google-key"

    def test_reads_google_cloud_key(self, monkeypatch) -> None:
        monkeypatch.setenv("GOOGLE_API_KEY", "google-cloud-key")
        assert config.api_key() == "google-cloud-key"

    def test_openai_wins_when_several_are_set(self, monkeypatch) -> None:
        monkeypatch.setenv("GOOGLE_API_KEY", "google-key")
        monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
        monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
        assert config.api_key() == "sk-openai"

    def test_blank_values_are_ignored(self, monkeypatch) -> None:
        monkeypatch.setenv("OPENAI_API_KEY", "   ")
        monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
        assert config.api_key() == "gemini-key"

    def test_all_blank_is_none(self, monkeypatch) -> None:
        for name in config.API_KEY_ENV_VARS:
            monkeypatch.setenv(name, "")
        assert config.api_key() is None

    def test_example_value_is_rejected_not_sent_to_the_provider(
        self, monkeypatch
    ) -> None:
        """Copying .env.example verbatim must not look like a bad key."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-...")

        with pytest.raises(ConfigurationError) as caught:
            config.api_key()

        message = str(caught.value)
        assert ".env.example" in message
        assert "OPENAI_API_KEY" in message

    def test_example_value_is_rejected_wherever_it_appears(self, monkeypatch) -> None:
        monkeypatch.setenv("GEMINI_API_KEY", "your-key-here")

        with pytest.raises(ConfigurationError):
            config.api_key()

    def test_a_real_key_is_not_mistaken_for_a_placeholder(self, monkeypatch) -> None:
        monkeypatch.setenv("GEMINI_API_KEY", "AQ.Ab8RN6Kreallookingkey123")
        assert config.api_key() == "AQ.Ab8RN6Kreallookingkey123"


class TestOtherSettings:
    def test_model_defaults_to_gpt_4o_mini(self) -> None:
        assert config.default_model() == "gpt-4o-mini"

    def test_model_can_be_overridden(self, monkeypatch) -> None:
        monkeypatch.setenv(config.ENV_MODEL, "gemini-3.8-flash")
        assert config.default_model() == "gemini-3.8-flash"

    def test_base_url_is_unset_by_default(self) -> None:
        assert config.base_url() is None

    def test_base_url_can_be_pointed_at_google(self, monkeypatch) -> None:
        monkeypatch.setenv(
            config.ENV_BASE_URL,
            "https://generativelanguage.googleapis.com/v1beta/openai/",
        )
        assert config.base_url() == "https://generativelanguage.googleapis.com/v1beta/openai/"

    def test_numeric_settings_fall_back_when_unparseable(self, monkeypatch) -> None:
        monkeypatch.setenv(config.TOKEN_BUDGET_ENV, "not-a-number")
        monkeypatch.setenv(config.MATCH_THRESHOLD_ENV, "")
        assert config.token_budget() == config.DEFAULT_TOKEN_BUDGET
        assert config.match_threshold() == config.DEFAULT_MATCH_THRESHOLD
