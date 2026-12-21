"""The LLM: Azure OpenAI through the openai client on Azure's v1 API."""
from __future__ import annotations

import openai
from openai import OpenAI

from picorag.config import Settings

REQUIRED = {"AZURE_OPENAI_ENDPOINT": "azure_endpoint", "AZURE_OPENAI_API_KEY": "azure_api_key",
            "AZURE_OPENAI_CHAT_DEPLOYMENT": "azure_deployment"}
MAX_TOKENS = 2000
RETRIES = 3
TIMEOUT = 60
HINTS = {401: "check AZURE_OPENAI_API_KEY",
         404: "check AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_CHAT_DEPLOYMENT",
         429: "rate limit reached: try again in a minute"}


class LLMError(Exception):
    """No usable reply: missing settings, an API error, a refusal or a cut-off reply."""


def missing(settings: Settings) -> list[str]:
    return [name for name, attr in REQUIRED.items() if not getattr(settings, attr)]


def v1_url(endpoint: str) -> str:
    base = endpoint.rstrip("/")
    return (base if base.endswith("/openai/v1") else base + "/openai/v1") + "/"


class AzureLLM:
    def __init__(self, settings: Settings):
        if missing(settings):
            raise LLMError(f"Azure OpenAI isn't set up: set {', '.join(missing(settings))} "
                           "in .env (see .env.example).")
        self.deployment = settings.azure_deployment
        self.model = self.deployment
        self.client = OpenAI(base_url=v1_url(settings.azure_endpoint),
                             api_key=settings.azure_api_key, max_retries=RETRIES, timeout=TIMEOUT)

    def _reply(self, messages: list[dict], **options) -> str:
        try:
            response = self.client.chat.completions.create(
                model=self.deployment, messages=messages, temperature=0,
                max_completion_tokens=MAX_TOKENS, **options)
        except openai.APIStatusError as exc:
            hint = HINTS.get(exc.status_code, "")
            raise LLMError(f"Azure OpenAI error {exc.status_code}"
                           f"{': ' + hint if hint else ''} ({exc.message})") from exc
        except openai.APIError as exc:
            raise LLMError(f"Can't reach Azure OpenAI: {exc.message}") from exc
        choice = response.choices[0]
        self.model = response.model or self.model
        if choice.message.refusal:
            raise LLMError(f"The model refused to answer: {choice.message.refusal}")
        if choice.finish_reason == "length":
            raise LLMError("The model's reply was cut off (too long).")
        if choice.finish_reason == "content_filter":
            raise LLMError("Azure's content filter blocked the reply.")
        return choice.message.content or ""

    def complete(self, system: str, user: str) -> str:
        return self._reply([{"role": "system", "content": system},
                            {"role": "user", "content": user}])

    def json(self, messages: list[dict], schema: dict, name: str = "answer") -> str:
        return self._reply(messages, response_format={
            "type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}})
