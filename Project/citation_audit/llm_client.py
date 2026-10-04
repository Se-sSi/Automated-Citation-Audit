"""Language model access behind a one-method interface."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel, ValidationError

from .errors import ModelRequestError

if TYPE_CHECKING:
    from openai.types.chat import ChatCompletionMessageParam

T = TypeVar("T", bound=BaseModel)

SYSTEM_PROMPT = (
    "You extract bibliographic references from documents. You never invent data: every field you "
    "return must be supported by text present in the document. You never return URLs, DOIs you "
    "cannot see printed in the text, or commentary of any kind."
)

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


@runtime_checkable
class ChatBackend(Protocol):
    """Anything that can turn a prompt plus document text into a validated object."""

    def complete(self, system: str, user: str, schema: type[T]) -> T:
        """Return an instance of `schema` built from the model's answer."""
        ...


class _SchemaUnsupported(Exception):
    """Internal signal that the endpoint cannot enforce a JSON schema."""


def _looks_like_schema_rejection(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(marker in message for marker in _JSON_MODE_MARKERS)


class OpenAIChatBackend:
    """Chat backend built on the OpenAI SDK.

    Works with OpenAI itself and with any OpenAI-compatible endpoint reached through
    `base_url`. Passing `provider` routes through the SDK's own provider factories,
    which is how non-OpenAI models such as those on Amazon Bedrock are reached.
    """

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        base_url: str | None = None,
        provider: Any = None,
        temperature: float = 0.0,
        max_retries: int = 3,
        timeout: float = 120.0,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ModelRequestError(
                "An API key is required. Pass api_key=... or set OPENAI_API_KEY."
            )
        from openai import OpenAI

        try:
            if provider is not None:
                self._client = OpenAI(
                    provider=provider, max_retries=max_retries, timeout=timeout
                )
            elif base_url:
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

    def _complete_strict(self, system: str, user: str, schema: type[T]) -> T:
        from openai import BadRequestError

        try:
            completion = self._client.chat.completions.parse(
                model=self._model,
                temperature=self._temperature,
                messages=self._messages(system, user),
                response_format=schema,
            )
        except BadRequestError as exc:
            if _looks_like_schema_rejection(exc):
                raise _SchemaUnsupported(str(exc)) from exc
            # Lead with what the provider actually said. Guessing at the cause
            # first misleads: an invalid key also arrives as a 400, and the
            # useful wording is in the detail.
            raise ModelRequestError(
                f"The provider rejected the request (HTTP 400): {exc}. "
                f"Check that model '{self._model}' is correct and that the key is "
                f"valid for this endpoint."
            ) from exc
        except Exception as exc:
            raise ModelRequestError(f"The model request failed: {exc}") from exc

        message = completion.choices[0].message
        refusal = getattr(message, "refusal", None)
        if refusal:
            raise ModelRequestError(f"The model refused to answer: {refusal}")
        parsed = getattr(message, "parsed", None)
        if parsed is None:
            raise ModelRequestError(
                "The model returned a response that did not match the expected schema. "
                "Try a different model, or one with structured-output support."
            )
        return parsed

    def _complete_json_mode(self, system: str, user: str, schema: type[T]) -> T:
        prompt = f"{user}\n\n{_SCHEMA_HINT.format(schema=self._schema_text(schema))}"
        try:
            completion = self._client.chat.completions.create(
                model=self._model,
                temperature=self._temperature,
                messages=self._messages(system, prompt),
                response_format={"type": "json_object"},
            )
        except Exception as exc:
            raise ModelRequestError(
                "The model rejected JSON-mode output, so this endpoint supports neither "
                f"schema enforcement nor JSON mode. Details: {exc}"
            ) from exc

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