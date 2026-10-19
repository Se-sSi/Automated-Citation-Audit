"""Every setting, read from config.toml.

API keys are not stored here. Each provider names an environment variable with
`key_env`, and the key is read from that variable at load time, so secrets stay out
of config.toml and out of version control.
"""

from __future__ import annotations

import logging
import os
import tomllib
from dataclasses import dataclass, field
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

DEFAULT_CHUNK_TOKENS = 3000  # 3000 tokens per request: ~4-5 pages, enough for 4-8 citations
DEFAULT_MATCH_THRESHOLD = 0.75

# Seconds to wait for one model request before giving up. A remote provider keeps this
# so a hung request cannot stall a run forever. A model server on this machine never
# rate limits and can be slow - a small model on a laptop may take minutes on a long
# document - so it gets no timeout by default.
DEFAULT_REQUEST_TIMEOUT = 120.0
_LOCAL_HOST_MARKERS = ("localhost", "127.0.0.1", "0.0.0.0", "::1")


def is_local_base_url(base_url: str) -> bool:
    """True when the endpoint is a server on this machine, such as Ollama."""
    host = (base_url or "").lower()
    return any(marker in host for marker in _LOCAL_HOST_MARKERS)


def default_request_timeout(base_url: str) -> float | None:
    """The timeout to use when a provider does not set one itself."""
    return None if is_local_base_url(base_url) else DEFAULT_REQUEST_TIMEOUT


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
    # Extra JSON merged into every request body. OpenRouter reads it to enforce its
    # routing and data policies; other providers ignore it. Kept out of equality and
    # hashing so the frozen dataclass stays hashable.
    extra_body: dict[str, Any] | None = field(default=None, compare=False, hash=False)
    # Seconds to wait for a reply, or None to never time out. A local server such as
    # Ollama is left unlimited by default.
    timeout: float | None = DEFAULT_REQUEST_TIMEOUT
    # How many tokens the model may write, or None to accept the provider's own
    # default. Providers default to a small allowance, which reasoning models spend
    # entirely on thinking - they then return no JSON at all, only a 400 saying the
    # completion cap was reached before the answer started.
    max_completion_tokens: int | None = None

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
    chunk_tokens: int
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
            f'for example ["openai/gpt-oss-120b", "openrouter/free"].'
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


def _env_value(env_name: str) -> str:
    """The value of an environment variable, or "" when it is unset or blank."""
    return os.environ.get(env_name, "").strip() if env_name else ""


def _api_key(
    entry: dict[str, Any],
    field_name: str = "key",
    env_field_name: str = "key_env",
) -> str:
    """Resolve a key: the named environment variable first, then an inline value.

    `key_env` names an environment variable, which keeps the secret out of
    config.toml and out of version control. A literal value is still honoured as a
    fallback, which is convenient for local servers such as Ollama whose key is only
    a placeholder.
    """
    from_env = _env_value(_text(entry, env_field_name))
    return from_env if _usable_key(from_env) else _text(entry, field_name)


def _extra_body(entry: dict[str, Any], label: str, path: Path) -> dict[str, Any] | None:
    """Read the optional per-provider request extras, such as a data policy.

    `reasoning_effort` on the same block is folded in here, because it travels in the
    same place: a top-level field in the request body. "none" skips a thinking model's
    internal reasoning, which on a local GPU is time spent for an answer the program
    never reads.
    """
    value = entry.get("extra_body")
    if value is None:
        extra: dict[str, Any] = {}
    elif not isinstance(value, dict):
        raise ConfigurationError(
            f'"extra_body" for {label} in {path.name} must be a table, for example '
            f'extra_body = {{ provider = {{ data_collection = "deny" }} }}.'
        )
    else:
        extra = dict(value)

    effort = entry.get("reasoning_effort")
    if effort is not None:
        if not isinstance(effort, str) or not effort.strip():
            raise ConfigurationError(
                f'"reasoning_effort" for {label} in {path.name} must be text, for '
                f'example reasoning_effort = "none".'
            )
        extra["reasoning_effort"] = effort.strip()
    return extra or None


def _request_timeout(
    entry: dict[str, Any], base_url: str, label: str, path: Path
) -> float | None:
    """A provider's own timeout in seconds, or a default based on where it runs.

    A value of 0 means never time out. When the setting is absent, a local server is
    left unlimited and a remote provider gets the default, so a slow local model is
    not cut off mid-answer.
    """
    value = entry.get("timeout")
    if value is None:
        return default_request_timeout(base_url)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ConfigurationError(
            f'"timeout" for {label} in {path.name} must be a number of seconds. Use 0 '
            f"to never time out."
        )
    if value < 0:
        raise ConfigurationError(
            f'"timeout" for {label} in {path.name} cannot be negative. Use 0 to never '
            f"time out."
        )
    return None if value == 0 else float(value)


def _completion_budget(entry: dict[str, Any], label: str, path: Path) -> int | None:
    """A provider's own completion-token cap, or None to accept its default.

    Set this on a reasoning model's provider: without a cap, the model can spend the
    provider's whole default allowance thinking and return an empty answer that fails
    JSON validation.
    """
    value = entry.get("max_completion_tokens")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigurationError(
            f'"max_completion_tokens" for {label} in {path.name} must be a whole '
            f"number of tokens, or 0 to keep the provider's own default."
        )
    if value < 0:
        raise ConfigurationError(
            f'"max_completion_tokens" for {label} in {path.name} cannot be negative. '
            f"Use 0 to keep the provider's own default."
        )
    return value or None


def _targets_from_providers(
    providers: list[Any], path: Path
) -> tuple[ModelTarget, ...]:
    """Flatten the [[providers]] list into an ordered list of model targets.

    Order is the order in the file: providers first, then each provider's models in
    the order they are written. A provider whose key cannot be found - neither the
    environment variable named by key_env nor an inline key - is skipped rather than
    rejected, so an unused Groq or Ollama block can sit in the file without breaking
    the run.
    """
    targets: list[ModelTarget] = []
    for position, entry in enumerate(providers, start=1):
        if not isinstance(entry, dict):
            raise ConfigurationError(
                f"[[providers]] block {position} in {path.name} must be a table."
            )
        label = _text(entry, "name") or f"provider {position}"
        base_url = _text(entry, "base_url")
        key = _api_key(entry)
        models = _text_list(entry, "models")
        if not models:
            raise ConfigurationError(
                f'"{label}" in {path.name} lists no models. Add at least one name, or '
                f"delete the whole [[providers]] block if you are not using it."
            )
        if not _usable_key(key):
            env_name = _text(entry, "key_env")
            hint = (
                f"environment variable {env_name} is not set"
                if env_name
                else "no key is filled in"
            )
            logger.warning(
                "Skipping provider %r: %s. Set it and open a new terminal so a new "
                "process sees it.",
                label,
                hint,
            )
            continue
        extra = _extra_body(entry, label, path)
        timeout = _request_timeout(entry, base_url, label, path)
        budget = _completion_budget(entry, label, path)
        targets.extend(
            ModelTarget(
                label,
                base_url,
                key,
                model,
                extra_body=extra,
                timeout=timeout,
                max_completion_tokens=budget,
            )
            for model in models
        )
    return tuple(targets)


def _targets_from_single_model(model: dict[str, Any], path: Path) -> tuple[ModelTarget, ...]:
    """Read the older single [model] table, so existing config files keep working."""
    key = _api_key(model)
    if not _usable_key(key):
        raise ConfigurationError(
            f"[model] has no key in {path.name}. Set the environment variable named by "
            f"key_env, or paste a real key there, or switch to the [[providers]] list. "
            f"Get a free OpenRouter key at https://openrouter.ai/keys"
        )
    name = _text(model, "name")
    if not name:
        raise ConfigurationError(f'[model] name in {path.name} is empty.')
    base_url = _text(model, "base_url")
    extra = _extra_body(model, "model", path)
    timeout = _request_timeout(model, base_url, "model", path)
    budget = _completion_budget(model, "model", path)
    return (
        ModelTarget(
            "model",
            base_url,
            key,
            name,
            extra_body=extra,
            timeout=timeout,
            max_completion_tokens=budget,
        ),
    )


def load(path: Path | str = CONFIG_PATH) -> Settings:
    """Read config.toml. Raises ConfigurationError with a fixable message."""
    path = Path(path)
    if not path.exists():
        raise ConfigurationError(
            f"{path.name} not found next to main.py. Copy config.example.toml to "
            f"{path.name} and set the provider keys in your environment, then run again."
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
            f"No usable model in {path.name}. Every [[providers]] block needs a key - "
            f"either the environment variable named by key_env or an inline key - and "
            f"at least one model name. Get a free OpenRouter key at "
            f"https://openrouter.ai/keys"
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

    chunk_size = _number(limits, "chunk_tokens", float(DEFAULT_CHUNK_TOKENS))
    if chunk_size < 0:
        raise ConfigurationError(
            f"[limits] chunk_tokens in {path.name} cannot be negative. Use 0 to disable chunking "
            f"(legacy behavior) or a positive number of tokens to split the document."
        )
    if "token_budget" in limits and "chunk_tokens" not in limits:
        logger.warning(
            "[limits] token_budget in %s was renamed to chunk_tokens: it controls how "
            "the document is split into requests, not a spending cap. Using the "
            "default of %s tokens per chunk.",
            path.name,
            DEFAULT_CHUNK_TOKENS,
        )

    first = targets[0]
    return Settings(
        key=first.key,
        base_url=first.base_url,
        model=first.model,
        targets=targets,
        system_prompt=_text(prompt, "system"),
        task_prompt=task_prompt,
        chunk_tokens=int(chunk_size),
        match_threshold=threshold,
        mailto=_text(resolution, "mailto"),
        openalex_key=_api_key(resolution, "openalex_key", "openalex_key_env"),
        books_enabled=_flag(resolution, "books", True),
        output_path=_text(output, "path"),
    )
