"""Every setting, read from config.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import ConfigurationError

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.toml"
EXAMPLE_PATH = CONFIG_PATH.with_name("config.example.toml")

# Values that mean the key was never filled in. Sending one to a provider comes
# back as an authentication error that looks like a wrong key rather than an
# unfinished setup, so it is caught here instead.
PLACEHOLDER_KEYS = frozenset(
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
        "",
    }
)

DEFAULT_TOKEN_BUDGET = 120_000
DEFAULT_MATCH_THRESHOLD = 0.75


@dataclass(frozen=True)
class Settings:
    """Everything the tool needs, from one file."""

    key: str
    base_url: str
    model: str
    system_prompt: str
    task_prompt: str
    token_budget: int
    match_threshold: float
    mailto: str
    openalex_key: str


def _table(data: dict[str, Any], name: str) -> dict[str, Any]:
    section = data.get(name, {})
    if not isinstance(section, dict):
        raise ConfigurationError(f'[{name}] in config.toml must be a section.')
    return section


def _text(section: dict[str, Any], name: str, fallback: str = "") -> str:
    value = section.get(name, fallback)
    if not isinstance(value, str):
        raise ConfigurationError(f'"{name}" in config.toml must be text.')
    return value.strip()


def _number(section: dict[str, Any], name: str, fallback: float) -> float:
    value = section.get(name, fallback)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ConfigurationError(f'"{name}" in config.toml must be a number.')
    return float(value)


def load(path: Path | str = CONFIG_PATH) -> Settings:
    """Read config.toml. Raises ConfigurationError with a fixable message."""
    path = Path(path)
    if not path.exists():
        raise ConfigurationError(
            f"{path.name} not found next to main.py. Copy config.example.toml to "
            f"{path.name}, put your API key in it, and run again."
        )

    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigurationError(f"{path.name} is not valid TOML: {exc}") from exc

    model = _table(data, "model")
    prompt = _table(data, "prompt")
    limits = _table(data, "limits")
    resolution = _table(data, "resolution")

    key = _text(model, "key")
    if key.lower() in PLACEHOLDER_KEYS:
        raise ConfigurationError(
            f'[model] key in {path.name} is empty or still the example value. Paste '
            f"your real key there. Get a free Gemini key at "
            f"https://aistudio.google.com/apikey"
        )

    name = _text(model, "name")
    if not name:
        raise ConfigurationError(f'[model] name in {path.name} is empty.')

    task_prompt = _text(prompt, "task")
    if not task_prompt:
        raise ConfigurationError(f'[prompt] task in {path.name} is empty.')

    threshold = _number(limits, "match_threshold", DEFAULT_MATCH_THRESHOLD)
    if not 0.0 < threshold <= 1.0:
        raise ConfigurationError(
            f"[limits] match_threshold in {path.name} must be between 0 and 1, "
            f"not {threshold}."
        )

    budget = _number(limits, "token_budget", float(DEFAULT_TOKEN_BUDGET))
    if budget <= 0:
        raise ConfigurationError(f"[limits] token_budget in {path.name} must be positive.")

    return Settings(
        key=key,
        base_url=_text(model, "base_url"),
        model=name,
        system_prompt=_text(prompt, "system"),
        task_prompt=task_prompt,
        token_budget=int(budget),
        match_threshold=threshold,
        mailto=_text(resolution, "mailto"),
        openalex_key=_text(resolution, "openalex_key"),
    )
