"""Configurable, provider-agnostic LLM client (zero hardcoded keys)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


class LLMClientError(RuntimeError):
    """Raised when an external LLM provider call fails or is misconfigured."""


class LLMClient:
    """Thin async/sync wrapper supporting OpenAI, Gemini, Anthropic, Ollama, or OpenAI-compatible APIs."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def is_llm_configured(self) -> bool:
        provider = self.settings.llm_provider
        if provider == "rule_based":
            return False
        if provider == "ollama":
            return True
        if provider == "openai_compatible":
            return bool(self.settings.llm_base_url)
        return bool(self.settings.resolve_llm_api_key())

    @property
    def active_provider_label(self) -> str:
        if not self.is_llm_configured:
            return "rule_based"
        model = self.settings.llm_model or self._default_model()
        return f"{self.settings.llm_provider}:{model}"

    def _default_model(self) -> str:
        defaults = {
            "openai": "gpt-4o-mini",
            "gemini": "gemini-2.0-flash",
            "anthropic": "claude-3-5-sonnet-latest",
            "ollama": "llama3.1",
            "openai_compatible": "gpt-4o-mini",
        }
        return defaults.get(self.settings.llm_provider, "default")

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        json_mode: bool = False,
    ) -> str:
        """Execute a synchronous chat completion against the configured provider."""
        if not self.is_llm_configured:
            raise LLMClientError(
                f"LLM provider '{self.settings.llm_provider}' is not configured with credentials."
            )

        provider = self.settings.llm_provider
        timeout = httpx.Timeout(self.settings.llm_timeout_seconds)

        if provider in {"openai", "openai_compatible"}:
            return self._call_openai_compatible(system_prompt, user_prompt, json_mode, timeout)
        if provider == "gemini":
            return self._call_gemini(system_prompt, user_prompt, json_mode, timeout)
        if provider == "anthropic":
            return self._call_anthropic(system_prompt, user_prompt, timeout)
        if provider == "ollama":
            return self._call_ollama(system_prompt, user_prompt, json_mode, timeout)

        raise LLMClientError(f"Unsupported LLM provider: {provider}")

    def _call_openai_compatible(
        self,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool,
        timeout: httpx.Timeout,
    ) -> str:
        base_url = (self.settings.llm_base_url or "https://api.openai.com/v1").rstrip("/")
        url = f"{base_url}/chat/completions"
        api_key = self.settings.resolve_llm_api_key()
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        payload: dict[str, Any] = {
            "model": self.settings.llm_model or self._default_model(),
            "temperature": self.settings.llm_temperature,
            "max_tokens": self.settings.llm_max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                raise LLMClientError(f"OpenAI-compatible error {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
        return str(data["choices"][0]["message"]["content"])

    def _call_gemini(
        self,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool,
        timeout: httpx.Timeout,
    ) -> str:
        model = self.settings.llm_model or self._default_model()
        api_key = self.settings.resolve_llm_api_key()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        generation_config: dict[str, Any] = {
            "temperature": self.settings.llm_temperature,
            "maxOutputTokens": self.settings.llm_max_tokens,
        }
        if json_mode:
            generation_config["responseMimeType"] = "application/json"

        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": generation_config,
        }
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, params={"key": api_key}, json=payload)
            if resp.status_code >= 400:
                raise LLMClientError(f"Gemini API error {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
        return str(data["candidates"][0]["content"]["parts"][0]["text"])

    def _call_anthropic(
        self,
        system_prompt: str,
        user_prompt: str,
        timeout: httpx.Timeout,
    ) -> str:
        api_key = self.settings.resolve_llm_api_key()
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.llm_model or self._default_model(),
            "max_tokens": self.settings.llm_max_tokens,
            "temperature": self.settings.llm_temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                raise LLMClientError(f"Anthropic API error {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
        return str(data["content"][0]["text"])

    def _call_ollama(
        self,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool,
        timeout: httpx.Timeout,
    ) -> str:
        base_url = (self.settings.llm_base_url or "http://localhost:11434").rstrip("/")
        url = f"{base_url}/api/chat"
        payload: dict[str, Any] = {
            "model": self.settings.llm_model or self._default_model(),
            "stream": False,
            "options": {"temperature": self.settings.llm_temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["format"] = "json"
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload)
            if resp.status_code >= 400:
                raise LLMClientError(f"Ollama error {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
        return str(data["message"]["content"])
