"""Optional configuration read from the environment."""

from __future__ import annotations

import os

from .errors import ConfigurationError

DEFAULT_MODEL = "gpt-4o-mini"

ENV_MODEL = "CITATION_AUDIT_MODEL"
ENV_BASE_URL = "CITATION_AUDIT_BASE_URL"
ENV_OPENALEX_KEY = "OPENALEX_API_KEY"
ENV_MAILTO = "CITATION_AUDIT_MAILTO"

# Checked in order. The Google names come second so a Gemini-only setup works
# without having to copy the key into a variable named after another provider.
API_KEY_ENV_VARS = ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY")

TOKEN_BUDGET_ENV = "CITATION_AUDIT_TOKEN_BUDGET"
DEFAULT_TOKEN_BUDGET = 120_000

MATCH_THRESHOLD_ENV = "CITATION_AUDIT_MATCH_THRESHOLD"
DEFAULT_MATCH_THRESHOLD = 0.75

_dotenv_loaded = False


def _load_dotenv_once() -> None:
    """Pick up a local .env file, if python-dotenv is installed.

    Real environment variables win, so this only fills in blanks.
    """
    global _dotenv_loaded
    if _dotenv_loaded:
        return
    _dotenv_loaded = True
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(override=False)


def _env_str(name: str) -> str | None:
    _load_dotenv_once()
    raw = os.environ.get(name)
    if not isinstance(raw, str):
        return None
    stripped = raw.strip()
    return stripped or None


# Values that mean "this is still the example". Sending one of these to a
# provider produces a confusing authentication error that looks like a bad key,
# so it is caught here instead.
_PLACEHOLDER_KEYS = frozenset(
    {
        "sk-...",
        "your-key-here",
        "your-key",
        "changeme",
        "change-me",
        "todo",
        "none",
        "null",
        "xxx",
    }
)


def api_key() -> str | None:
    """The model provider's key, whichever of the known variables holds it."""
    for name in API_KEY_ENV_VARS:
        value = _env_str(name)
        if not value:
            continue
        if value.strip().lower() in _PLACEHOLDER_KEYS:
            raise ConfigurationError(
                f"{name} still holds the example value {value!r} from .env.example. "
                f"Put your real key there, or delete the line to be asked for one "
                f"on the command line."
            )
        return value
    return None


def _env_float(name: str, fallback: float) -> float:
    raw = _env_str(name)
    if raw is None:
        return fallback
    try:
        return float(raw)
    except ValueError:
        return fallback


def default_model() -> str:
    return _env_str(ENV_MODEL) or DEFAULT_MODEL


def base_url() -> str | None:
    return _env_str(ENV_BASE_URL)


def openalex_api_key() -> str | None:
    return _env_str(ENV_OPENALEX_KEY)


def mailto() -> str | None:
    return _env_str(ENV_MAILTO)


def token_budget() -> int:
    return int(_env_float(TOKEN_BUDGET_ENV, float(DEFAULT_TOKEN_BUDGET)))


def match_threshold() -> float:
    return _env_float(MATCH_THRESHOLD_ENV, DEFAULT_MATCH_THRESHOLD)