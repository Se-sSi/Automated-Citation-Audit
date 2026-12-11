"""Language model access, over any OpenAI-compatible endpoint."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TypeVar

from pydantic import BaseModel

from .errors import (
    ModelAnswerError,
    ModelRequestError,
    RequestTooLargeError,
    TruncatedResponseError,
)

if TYPE_CHECKING:
    from openai.types.chat import ChatCompletionMessageParam

T = TypeVar("T", bound=BaseModel)

# HTTP statuses that mean "try someone else": rate limited or temporarily overloaded.
_RETRYABLE_STATUS = frozenset({408, 409, 429, 500, 502, 503, 504})

# Requests are not retried inside the SDK. A 429 carries a Retry-After that can sleep
# ~40 seconds per attempt, and the router already has a faster answer: the next model,
# whose budget is separate. Retrying the same throttled key only delays that switch.
_DEFAULT_MAX_RETRIES = 0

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

# Wording that means the endpoint could not be reached at all. Retrying another
# provider is the only useful response: the request never reached a model.
_CONNECTION_MARKERS = (
    "connection error",
    "connection refused",
    "connection reset",
    "connect error",
    "server disconnected",
    "network is unreachable",
    "no route to host",
    "name resolution",
    "getaddrinfo",
    "temporary failure",
    "timed out",
    "timeout",
)

# Wording that means the request itself is too big for the model or the plan. Splitting
# the pages is the fix; switching models would send the same oversized request again.
_REQUEST_TOO_LARGE_MARKERS = (
    "request too large",
    "payload too large",
    "context_length_exceeded",
    "maximum context length",
    "context length",
    "too many tokens",
    "reduce the length",
)

# A provider can report a per-minute token budget as HTTP 413, not just 429: Groq does,
# with `"code": "rate_limit_exceeded"` and "on tokens per minute (TPM)". Splitting the
# pages cannot help there, because the same minutes are spent either way; the answer is
# the next model, whose budget is separate. These markers override the size reading.
_RATE_LIMIT_MARKERS = (
    "rate_limit_exceeded",
    "tokens per minute",
    "requests per minute",
    "(tpm)",
    "(rpm)",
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

# Wording that means the model answered but not with the schema it was given. That is
# a property of the model, not of the request, so the router may switch to the next
# model. A provider that rejects response_format itself uses different wording, so the
# schema-enforcement rule is not weakened.
_SCHEMA_FAILURE_MARKERS = (
    "json_validate_failed",
    "failed to generate json",
    "did not match the expected schema",
)

# Finish reasons that mean the answer was cut off before it was complete. "length"
# arrives as a successful HTTP 200 with truncated content (or, in the SDK's parse()
# path, as LengthFinishReasonError), never as a retryable error, so it needs its own
# signal for the caller to split the request and try again.
_TRUNCATED_FINISH_REASONS = frozenset({"length", "max_tokens"})


class _CompletionBudgetExceeded(Exception):
    """Internal signal that the model ran out of allowance before writing its answer."""


def _looks_like_completion_cap(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(marker in message for marker in _COMPLETION_CAP_MARKERS)


def is_unusable_answer(exc: Exception) -> bool:
    """True when this model answered with nothing the caller can use.

    Covers our own `ModelAnswerError` (a spent answer allowance, a refusal, an
    unparsable answer) and the wording a provider returns when its JSON did not match
    the requested schema. The fault is the model's, so the router tries the next one
    rather than aborting a run whose later models are healthy.
    """
    if isinstance(exc, ModelAnswerError):
        return True
    message = str(exc).lower()
    return any(marker in message for marker in _SCHEMA_FAILURE_MARKERS)


def is_connection_error(exc: Exception) -> bool:
    """True when the endpoint could not be reached, rather than refusing the request.

    A refused connection, a DNS failure and a timeout all mean the same thing to the
    caller: this provider is not answering, so try the next one.
    """
    from openai import APIConnectionError, APITimeoutError

    if isinstance(exc, APIConnectionError | APITimeoutError):
        return True
    message = str(exc).lower()
    return any(marker in message for marker in _CONNECTION_MARKERS)


def _is_rate_limit_message(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(marker in message for marker in _RATE_LIMIT_MARKERS)


def is_request_too_large(exc: Exception) -> bool:
    """True when the request exceeded the model's context or size allowance.

    A 413 is usually a size refusal, but Groq also uses it for a per-minute token
    budget. That one says so in the body, and belongs to `is_capacity_error` instead:
    no amount of splitting makes a minute's budget last longer.
    """
    from openai import APIStatusError

    if _is_rate_limit_message(exc):
        return False
    if isinstance(exc, APIStatusError) and exc.status_code == 413:
        return True
    message = str(exc).lower()
    return any(marker in message for marker in _REQUEST_TOO_LARGE_MARKERS)


def is_capacity_error(exc: Exception) -> bool:
    """True when the request failed because this model, key or endpoint is unavailable.

    Covers HTTP 429 and 503 from any provider, a 413 that reports a per-minute token
    budget, the wording they use, and an endpoint that cannot be reached at all. Only
    these failures are worth retrying somewhere else: a rejected key or a bad model
    name will be rejected by the next target too, so failing loudly is the honest
    answer.
    """
    from openai import APIConnectionError, APIStatusError, APITimeoutError

    if isinstance(exc, APIConnectionError | APITimeoutError):
        return True
    if isinstance(exc, APIStatusError) and exc.status_code in _RETRYABLE_STATUS:
        return True
    message = str(exc).lower()
    if is_connection_error(exc):
        return True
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
    `base_url`, which is how Groq, Cloudflare, Google Gemini and a local Ollama server
    are reached. `extra_body` carries provider-specific request fields, such as a
    data-policy block that refuses training on the request.
    """

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        base_url: str | None = None,
        extra_body: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_retries: int = _DEFAULT_MAX_RETRIES,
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
                raise ModelAnswerError(
                    f"The model spent its whole {self._max_completion_tokens}-token "
                    f"answer allowance thinking, so no answer reached the endpoint. "
                    f"Raise max_completion_tokens for this provider in config.toml, or "
                    f"use a model that answers without reasoning first."
                ) from exc
        try:
            return send(_AUTO_COMPLETION_BUDGET)
        except _CompletionBudgetExceeded as raised:
            raise ModelAnswerError(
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
                if is_request_too_large(exc):
                    raise RequestTooLargeError(
                        f"The request was too large for {self._model}: {exc}"
                    ) from exc
                if _looks_like_completion_cap(exc):
                    raise _CompletionBudgetExceeded(str(exc)) from exc
                if is_unusable_answer(exc):
                    raise ModelAnswerError(
                        f"The model did not return the requested citation schema: {exc}"
                    ) from exc
                # Lead with what the provider actually said rather than guessing at the
                # cause, because an invalid key also arrives as a 400 and the specific
                # wording in the detail is what identifies which one it was.
                raise ModelRequestError(
                    f"The provider rejected the request (HTTP 400): {exc}. "
                    f"Check that model '{self._model}' is correct and that the key is "
                    f"valid for this endpoint."
                ) from exc
            except Exception as exc:
                # A size 413 arrives here as the SDK's generic status error, and a
                # context overrun as a plain 400; both mean the page group must be
                # split. A 413 carrying a per-minute token budget is a rate limit and
                # falls through to the plain error, where the router fails over.
                if is_request_too_large(exc):
                    raise RequestTooLargeError(
                        f"The request was too large for {self._model}: {exc}"
                    ) from exc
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
                raise ModelAnswerError(f"The model refused to answer: {refusal}")
            parsed = getattr(message, "parsed", None)
            if parsed is None:
                raise ModelAnswerError(
                    "The model returned a response that did not match the expected "
                    "schema. Try a different model, or one with structured-output "
                    "support."
                )
            return parsed

        return self._request_budget(send)

    def complete(self, system: str, user: str, schema: type[T]) -> T:
        """Run one request and return the validated structured answer.

        Only endpoints that can enforce a JSON schema are supported. Every provider
        that ships in config.toml can: Ollama does, and so does Groq. An endpoint that
        rejects `response_format` raises here with the provider's own words, rather
        than being retried with a hand-written schema that no test exercises.
        """
        return self._complete_strict(system, user, schema)