"""Trying models in priority order until one of them answers.

config.toml lists providers and models in the order they should be used. This module
walks that list. When a model reports that it is rate limited, out of quota or
unavailable, the next model is tried, then the next provider, and so on. Every switch
is recorded, so a run that fell back to a different model can be told apart from one
that did not.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel

from .config import ModelTarget, Settings, default_request_timeout
from .errors import ModelRequestError, RequestTooLargeError
from .llm_client import OpenAIChatBackend, is_capacity_error, is_connection_error

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Keeps the explanation readable when a provider returns a wall of text.
_MAX_REASON_CHARS = 160

# Providers bury the useful sentence inside a JSON error blob, so extract it rather
# than echoing the whole body into the message.
_MESSAGE_PATTERN = re.compile(r"""['"]message['"]:\s*['"](.+?)['"]""")

# Wording that means the model answered but not with the schema it was given. That is
# a property of the model, not of the request, so the next model in the list may do
# better; without this, one malformed answer aborted a run whose later models were
# healthy. A provider that rejects response_format itself uses different wording, so
# the schema-enforcement rule is not weakened.
_SCHEMA_FAILURE_MARKERS = (
    "json_validate_failed",
    "failed to generate json",
    "did not match the expected schema",
)


def _is_schema_failure(exc: Exception) -> bool:
    """True when the model answered with something that was not the requested schema."""
    message = str(exc).lower()
    return any(marker in message for marker in _SCHEMA_FAILURE_MARKERS)


def _short_reason(exc: Exception) -> str:
    """One readable line out of a provider error, without the request-echo noise."""
    text = str(exc)
    found = _MESSAGE_PATTERN.search(text)
    if found:
        line = found.group(1)
    else:
        rows = [row.strip() for row in text.splitlines() if row.strip()]
        line = rows[0] if rows else exc.__class__.__name__
    # The callers add their own full stop; a reason that already ends in one would
    # otherwise read "... Connection error.."
    line = line.rstrip(". ")
    if len(line) > _MAX_REASON_CHARS:
        line = line[: _MAX_REASON_CHARS - 1].rstrip() + "…"
    return line


@dataclass(frozen=True)
class ModelSwitch:
    """One model giving way to the next."""

    from_label: str
    to_label: str
    reason: str


def make_router(
    cfg: Settings,
    *,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
) -> ModelRouter:
    """Build a router from settings, honouring a single-model override.

    Passing `model` replaces the configured priority order with that one model, so
    callers can point a run at a specific model for one request without editing
    config.toml.
    """
    if model:
        chosen = (
            ModelTarget(
                "override",
                base_url or "",
                api_key or cfg.key,
                model,
                timeout=default_request_timeout(base_url or ""),
            ),
        )
    else:
        chosen = cfg.targets
    return ModelRouter(chosen)


class ModelRouter:
    """Send each request to the highest-priority model that can still answer.

    The router moves forward only, so a model that has already reported itself out of
    capacity is not asked again for the rest of the run. Errors that switching cannot
    fix, such as a rejected key or an unknown model name, are raised immediately
    rather than silently degrading every later chunk.
    """

    def __init__(self, targets: tuple[ModelTarget, ...]) -> None:
        if not targets:
            raise ModelRequestError(
                "No models are configured. Add at least one [[providers]] block to "
                "config.toml with a key and a model name."
            )
        self._targets = list(targets)
        self._index = 0
        self._backends: dict[str, OpenAIChatBackend] = {}
        self.switches: list[ModelSwitch] = []

    @property
    def current(self) -> ModelTarget:
        return self._targets[self._index]

    @property
    def label(self) -> str:
        """The model currently in use, as provider/model."""
        return self.current.label

    @property
    def models_used(self) -> list[str]:
        """Every model that was used, in order, starting with the first one tried."""
        return [self._targets[0].label, *(switch.to_label for switch in self.switches)]

    @property
    def switched(self) -> bool:
        return bool(self.switches)

    def describe_plan(self) -> str:
        """The whole priority order, for the debug log."""
        return " -> ".join(target.label for target in self._targets)

    def _backend(self, target: ModelTarget) -> OpenAIChatBackend:
        backend = self._backends.get(target.label)
        if backend is None:
            backend = OpenAIChatBackend(
                target.key,
                target.model,
                base_url=target.base_url,
                extra_body=target.extra_body,
                timeout=target.timeout,
                max_completion_tokens=target.max_completion_tokens,
            )
            self._backends[target.label] = backend
        return backend

    def _retire_current(self, exc: Exception) -> None:
        """Record that the current model is out of capacity and step to the next one."""
        failed = self.current
        self._index += 1
        reason = _short_reason(exc)
        switch = ModelSwitch(failed.label, self.current.label, reason)
        self.switches.append(switch)
        logger.warning(
            "Model switch: %s -> %s (%s)", switch.from_label, switch.to_label, switch.reason
        )

    def complete(self, system: str, user: str, schema: type[T]) -> T:
        """Run one request, failing over to the next model when one is out of capacity."""
        attempted: list[str] = []
        failures: list[Exception] = []
        last: Exception | None = None

        while True:
            target = self.current
            attempted.append(target.label)
            try:
                return self._backend(target).complete(system, user, schema)
            except ModelRequestError as exc:
                last = exc
                failures.append(exc)
                if isinstance(exc, RequestTooLargeError):
                    # The caller splits the input and retries. Another model would
                    # receive exactly the same oversized request.
                    raise
                schema_failure = _is_schema_failure(exc)
                if not (is_capacity_error(exc) or schema_failure):
                    raise
                if self._index + 1 >= len(self._targets):
                    if schema_failure:
                        raise ModelRequestError(
                            "Every configured model failed to return a valid citation "
                            f"list. Tried {' then '.join(attempted)}. Last error: "
                            f"{_short_reason(last)}. Remove or replace the model that "
                            "cannot follow the schema."
                        ) from exc
                    break
                self._retire_current(exc)

        if failures and all(is_connection_error(exc) for exc in failures):
            raise ModelRequestError(
                "Could not reach any configured model endpoint. Tried "
                f"{' then '.join(attempted)}. Last error: {_short_reason(last)}. "
                "Start the local server (for example `ollama serve`) or enable "
                "another provider in config.toml."
            ) from last
        raise ModelRequestError(
            "Every configured model is out of capacity, so the audit cannot continue. "
            f"Tried {' then '.join(attempted)}. Last error: {_short_reason(last)}. "
            "Add another model or provider to config.toml, or wait for the limit to reset."
        ) from last
