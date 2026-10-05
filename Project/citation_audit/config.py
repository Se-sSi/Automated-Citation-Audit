"""Every setting, read from config.toml."""

from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import ConfigurationError

logger = logging.getLogger(__name__)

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
class ModelTarget:
    """One model on one provider: everything needed to send it a request.

    Targets are tried in the order they appear in config.toml. Each carries its own
    provider, so a local Ollama model, a free Groq key and a paid OpenAI key can sit
    in the same list.
    """

    provider: str
    base_url: str
    key: str
    model: str

    @property
    def label(self) -> str:
        return f"{self.provider}/{self.model}"


@dataclass(frozen=True)
class Settings:
    """Everything the tool needs, from one file."""

    key: str
    base_url: str
    model: str
    targets: tuple[ModelTarget, ...]
    system_prompt: str
    task_prompt: str
    token_budget: int
    match_threshold: float
    mailto: str
    openalex_key: str
    books_enabled: bool
    output_path: str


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


def _text_list(section: dict[str, Any], name: str) -> list[str]:
    value = section.get(name, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigurationError(
            f'"{name}" in config.toml must be a list of model names in quotes, '
            f'for example ["gemini-3.6-flash", "gemini-3.5-flash"].'
        )
    return [item.strip() for item in value if item.strip()]


def _number(section: dict[str, Any], name: str, fallback: float) -> float:
    value = section.get(name, fallback)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ConfigurationError(f'"{name}" in config.toml must be a number.')
    return float(value)


def _flag(section: dict[str, Any], name: str, fallback: bool) -> bool:
    value = section.get(name, fallback)
    if not isinstance(value, bool):
        raise ConfigurationError(f'"{name}" in config.toml must be true or false.')
    return value


def _usable_key(value: str) -> bool:
    return value.lower() not in PLACEHOLDER_KEYS


def _targets_from_providers(
    providers: list[Any], path: Path
) -> tuple[ModelTarget, ...]:
    """Flatten the [[providers]] list into an ordered list of model targets.

    Order is the order in the file: providers first, then each provider's models in
    the order they are written. A provider whose key is blank or still the example
    value is skipped rather than rejected, so an unused Groq or Ollama block can sit
    in the file without breaking the run.
    """
    targets: list[ModelTarget] = []
    for position, entry in enumerate(providers, start=1):
        if not isinstance(entry, dict):
            raise ConfigurationError(
                f"[[providers]] block {position} in {path.name} must be a table."
            )
        label = _text(entry, "name") or f"provider {position}"
        base_url = _text(entry, "base_url")
        key = _text(entry, "key")
        models = _text_list(entry, "models")
        if not models:
            raise ConfigurationError(
                f'"{label}" in {path.name} lists no models. Add at least one name, or '
                f"delete the whole [[providers]] block if you are not using it."
            )
        if not _usable_key(key):
            logger.info("Skipping provider %r: no API key filled in.", label)
            continue
        targets.extend(ModelTarget(label, base_url, key, model) for model in models)
    return tuple(targets)


def _targets_from_single_model(model: dict[str, Any], path: Path) -> tuple[ModelTarget, ...]:
    """Read the older single [model] table, so existing config files keep working."""
    key = _text(model, "key")
    if not _usable_key(key):
        raise ConfigurationError(
            f'[model] key in {path.name} is empty or still the example value. Paste '
            f"your real key there, or switch to the [[providers]] list. Get a free "
            f"Gemini key at https://aistudio.google.com/apikey"
        )
    name = _text(model, "name")
    if not name:
        raise ConfigurationError(f'[model] name in {path.name} is empty.')
    return (ModelTarget("model", _text(model, "base_url"), key, name),)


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
    output = _table(data, "output")

    providers = data.get("providers", [])
    if not isinstance(providers, list):
        raise ConfigurationError(
            f"[[providers]] in {path.name} must be a list of [[providers]] blocks."
        )

    targets = (
        _targets_from_providers(providers, path)
        if providers
        else _targets_from_single_model(model, path)
    )
    if not targets:
        raise ConfigurationError(
            f"No usable model in {path.name}. Every [[providers]] block needs a real "
            f"key and at least one model name. Get a free Gemini key at "
            f"https://aistudio.google.com/apikey"
        )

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

    first = targets[0]
    return Settings(
        key=first.key,
        base_url=first.base_url,
        model=first.model,
        targets=targets,
        system_prompt=_text(prompt, "system"),
        task_prompt=task_prompt,
        token_budget=int(budget),
        match_threshold=threshold,
        mailto=_text(resolution, "mailto"),
        openalex_key=_text(resolution, "openalex_key"),
        books_enabled=_flag(resolution, "books", True),
        output_path=_text(output, "path"),
    )
