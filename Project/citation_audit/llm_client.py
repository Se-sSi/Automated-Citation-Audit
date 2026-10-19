"""Language model access, over any OpenAI-compatible endpoint."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TypeVar

from pydantic import BaseModel, ValidationError

from .errors import ModelRequestError, TruncatedResponseError

if TYPE_CHECKING:
    from openai.types.chat import ChatCompletionMessageParam

T = TypeVar("T", bound=BaseModel)

_SCHEMA_HINT = (
    "Respond with a single JSON object and nothing else. It must match this shape:\n"
    "{schema}\n\n"
    "Rules: use an empty string, an empty list, or null when a field is unknown. Never invent "
    "values to fill a field."
)

_JSON_MODE_MARKERS = (
    "json_schema",
    "response_format",
    "json object",
    "structured output",
    "unsupported_value",
    "does not support",
    "not supported",
)

# HTTP statuses that mean "try someone else": rate limited or temporarily overloaded.
_RETRYABLE_STATUS = frozenset({408, 409, 429, 500, 502, 503, 504})

# Status codes are matched as whole numbers, never as loose text, because a provider
# error body can contain an unrelated number that looks like one. A quota error
# carrying a retry delay such as "'retryDelay': '40346s'" is otherwise read as a 403,
# which classifies it as a configuration fault and refuses to fail over from a
# genuine 429.
_CAPACITY_STATUS_PATTERN = re.compile(
    r"\b(?:" + "|".join(str(code) for code in sorted(_RETRYABLE_STATUS)) + r")\b"
)
_CONFIGURATION_STATUS_PATTERN = re.compile(r"\b(?:400|401|403|404|405|422)\b")

_CAPACITY_MARKERS = (
    "resource_exhausted",
    "quota",
    "rate limit",
    "rate_limit",
    "too many requests",
    "high demand",
    "overloaded",
    "capacity",
    "try again later",
    "timeout",
)

# Wording that means the target is misconfigured, so switching models cannot help.
_CONFIGURATION_MARKERS = (
    "invalid_api_key",
    "invalid api key",
    "incorrect api key",
    "unauthorized",
    "unauthenticated",
    "permission denied",
    "not found",
    "does not exist",
    "unknown model",
    "model not found",
    "invalid request",
)

# Completion tokens allowed when a provider's own default allowance ran out mid-answer.
# 16384 leaves room for a reasoning model on a three-page bibliography, which answered
# inside 13000 tokens when measured.
_AUTO_COMPLETION_BUDGET = 16384

# Wording a provider uses when the model spent its answer allowance thinking and never
# reached the answer. The reply is empty, so JSON validation fails and the message
# blames the prompt instead of the missing allowance.
_COMPLETION_CAP_MARKERS = (
    "max completion tokens",
    "max tokens reached",
    "max_tokens reached",
)

# Finish reasons that mean the answer was cut off before it was complete. "length"
# arrives as a successful HTTP 200 with truncated content (or, in the SDK's parse()
# path, as LengthFinishReasonError), never as a retryable error, so it needs its own
# signal for the caller to split the request and try again.
_TRUNCATED_FINISH_REASONS = frozenset({"length", "max_tokens"})


class _SchemaUnsupported(Exception):
    """Internal signal that the endpoint cannot enforce a JSON schema."""


class _CompletionBudgetExceeded(Exception):
    """Internal signal that the model ran out of allowance before writing its answer."""


def _looks_like_schema_rejection(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(marker in message for marker in _JSON_MODE_MARKERS)


def _looks_like_completion_cap(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(marker in message for marker in _COMPLETION_CAP_MARKERS)


def is_capacity_error(exc: Exception) -> bool:
    """True when the request failed because this model or key is out of capacity.

    Covers HTTP 429 and 503 from any provider, plus the wording they use. Only these
    failures are worth retrying somewhere else: a rejected key or a bad model name
    will be rejected by the next target too, so failing loudly is the honest answer.
    """
    from openai import APIStatusError

    if isinstance(exc, APIStatusError) and exc.status_code in _RETRYABLE_STATUS:
        return True
    message = str(exc).lower()
    looks_full = _CAPACITY_STATUS_PATTERN.search(message) or any(
        marker in message for marker in _CAPACITY_MARKERS
    )
    if not looks_full:
        return False
    # "model is not found" and friends are configuration mistakes, not capacity.
    misconfigured = _CONFIGURATION_STATUS_PATTERN.search(message) or any(
        marker in message for marker in _CONFIGURATION_MARKERS
    )
    return not misconfigured


class OpenAIChatBackend:
    """Chat backend built on the OpenAI SDK.

    Works with OpenAI itself and with any OpenAI-compatible endpoint reached through
    `base_url`, which is how OpenRouter, Groq, Cloudflare and Google Gemini models are
    reached. `extra_body` carries provider-specific request fields, such as
    OpenRouter's data-policy block.
    """

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        base_url: str | None = None,
        extra_body: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_retries: int = 3,
        timeout: float | None = 120.0,
        max_completion_tokens: int | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ModelRequestError(
                "An API key is required. Set the environment variable named by the "
                "provider's key_env in config.toml."
            )
        from openai import OpenAI

        try:
            if base_url:
                self._client = OpenAI(
                    api_key=api_key,
                    base_url=base_url,
                    max_retries=max_retries,
                    timeout=timeout,
                )
            else:
                self._client = OpenAI(
                    api_key=api_key, max_retries=max_retries, timeout=timeout
                )
        except Exception as exc:
            raise ModelRequestError(f"Could not create the model client: {exc}") from exc
        self._model = model
        self._temperature = temperature
        self._extra_body = extra_body or None
        self._max_completion_tokens = max_completion_tokens

    def _request_extras(self) -> dict[str, Any]:
        """Provider-specific request fields, empty for providers that need none."""
        return {"extra_body": self._extra_body} if self._extra_body else {}

    def _schema_text(self, schema: type[T]) -> str:
        return json.dumps(schema.model_json_schema(), indent=2)

    def _messages(self, system: str, user: str) -> list[ChatCompletionMessageParam]:
        from openai.types.chat import (
            ChatCompletionSystemMessageParam,
            ChatCompletionUserMessageParam,
        )

        return [
            ChatCompletionSystemMessageParam(role="system", content=system),
            ChatCompletionUserMessageParam(role="user", content=user),
        ]

    def _request_budget(self, send: Callable[[int | None], Any]) -> Any:
        """Run one request, retrying with room to finish if the answer ran out of it.

        A reasoning model can spend a provider's whole default completion allowance on
        thinking and return an empty answer, which arrives as a 400 blaming the prompt.
        That is a missing allowance rather than a bad request, so one more attempt with
        enough tokens to reach the answer is worth making.
        """
        try:
            return send(self._max_completion_tokens)
        except _CompletionBudgetExceeded as exc:
            if self._max_completion_tokens is not None:
                raise ModelRequestError(
                    f"The model spent its whole {self._max_completion_tokens}-token "
                    f"answer allowance thinking, so no answer reached the endpoint. "
                    f"Raise max_completion_tokens for this provider in config.toml, or "
                    f"use a model that answers without reasoning first."
                ) from exc
        try:
            return send(_AUTO_COMPLETION_BUDGET)
        except _CompletionBudgetExceeded as raised:
            raise ModelRequestError(
                f"The model still could not finish its answer within "
                f"{_AUTO_COMPLETION_BUDGET} tokens. Set max_completion_tokens for this "
                f"provider in config.toml to a larger number."
            ) from raised

    def _complete_strict(self, system: str, user: str, schema: type[T]) -> T:
        from openai import BadRequestError

        def send(budget: int | None) -> T:
            kwargs = {"max_completion_tokens": budget} if budget else {}
            try:
                completion = self._client.chat.completions.parse(
                    model=self._model,
                    temperature=self._temperature,
                    messages=self._messages(system, user),
                    response_format=schema,
                    **kwargs,
                    **self._request_extras(),
                )
            except BadRequestError as exc:
                if _looks_like_schema_rejection(exc):
                    raise _SchemaUnsupported(str(exc)) from exc
                if _looks_like_completion_cap(exc):
                    raise _CompletionBudgetExceeded(str(exc)) from exc
                # Lead with what the provider actually said rather than guessing at the
                # cause, because an invalid key also arrives as a 400 and the specific
                # wording in the detail is what identifies which one it was.
                raise ModelRequestError(
                    f"The provider rejected the request (HTTP 400): {exc}. "
                    f"Check that model '{self._model}' is correct and that the key is "
                    f"valid for this endpoint."
                ) from exc
            except Exception as exc:
                # The SDK raises this itself when structured output ran out of tokens,
                # before any of the handlers above can see the completion object.
                if type(exc).__name__ == "LengthFinishReasonError":
                    raise TruncatedResponseError(
                        "The model ran out of output tokens before finishing its "
                        "answer, so the citation list was cut off."
                    ) from exc
                raise ModelRequestError(f"The model request failed: {exc}") from exc

            finish_reason = getattr(completion.choices[0], "finish_reason", None)
            if finish_reason in _TRUNCATED_FINISH_REASONS:
                raise TruncatedResponseError(
                    "The model ran out of output tokens before finishing its answer "
                    f"(finish_reason='{finish_reason}'), so the citation list was cut off."
                )

            message = completion.choices[0].message
            refusal = getattr(message, "refusal", None)
            if refusal:
                raise ModelRequestError(f"The model refused to answer: {refusal}")
            parsed = getattr(message, "parsed", None)
            if parsed is None:
                raise ModelRequestError(
                    "The model returned a response that did not match the expected "
                    "schema. Try a different model, or one with structured-output "
                    "support."
                )
            return parsed

        return self._request_budget(send)

    def _complete_json_mode(self, system: str, user: str, schema: type[T]) -> T:
        prompt = f"{user}\n\n{_SCHEMA_HINT.format(schema=self._schema_text(schema))}"

        def send(budget: int | None) -> Any:
            kwargs = {"max_completion_tokens": budget} if budget else {}
            try:
                return self._client.chat.completions.create(
                    model=self._model,
                    temperature=self._temperature,
                    messages=self._messages(system, prompt),
                    response_format={"type": "json_object"},
                    **kwargs,
                    **self._request_extras(),
                )
            except Exception as exc:
                if _looks_like_completion_cap(exc):
                    raise _CompletionBudgetExceeded(str(exc)) from exc
                raise ModelRequestError(
                    "The model rejected JSON-mode output, so this endpoint supports "
                    f"neither schema enforcement nor JSON mode. Details: {exc}"
                ) from exc

        completion = self._request_budget(send)

        finish_reason = getattr(completion.choices[0], "finish_reason", None)
        if finish_reason in _TRUNCATED_FINISH_REASONS:
            raise TruncatedResponseError(
                "The model ran out of output tokens before finishing its answer "
                f"(finish_reason='{finish_reason}'), so the citation list was cut off."
            )

        content = completion.choices[0].message.content or ""
        try:
            return schema.model_validate_json(content)
        except ValidationError as exc:
            raise ModelRequestError(
                f"The model's JSON did not match the expected schema: {exc}"
            ) from exc
        except ValueError as exc:
            raise ModelRequestError(f"The model did not return valid JSON: {exc}") from exc

    def complete(self, system: str, user: str, schema: type[T]) -> T:
        try:
            return self._complete_strict(system, user, schema)
        except _SchemaUnsupported:
            return self._complete_json_mode(system, user, schema)