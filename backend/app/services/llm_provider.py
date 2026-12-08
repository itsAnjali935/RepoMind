"""Configurable LLM provider interface and Ollama implementation."""

from abc import ABC, abstractmethod
from typing import Any

import httpx

from app.exceptions import DependencyUnavailableError
from app.schemas import DependencyStatus


class LLMProvider(ABC):
    """Abstract interface for local or remote LLM providers."""

    model_name: str

    @abstractmethod
    def health_check(self) -> DependencyStatus:
        """Check connectivity and model availability without raising."""

    @abstractmethod
    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        format_json: bool = False,
    ) -> str:
        """Generate a completion given system and user prompts."""


class OllamaProvider(LLMProvider):
    """Local Ollama LLM provider communicating over HTTP."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model_name: str = "qwen2.5-coder:3b",
        timeout_seconds: float = 120.0,
        temperature: float = 0.1,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self.temperature = temperature

    def health_check(self) -> DependencyStatus:
        try:
            with httpx.Client(timeout=min(5.0, self.timeout_seconds)) as client:
                resp = client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            return DependencyStatus(
                name="ollama",
                status="unavailable",
                detail=f"Cannot reach Ollama at {self.base_url}: {exc}",
                setup_hint=(
                    f"Install/start Ollama (`ollama serve`) and pull the model: "
                    f"`ollama pull {self.model_name}`."
                ),
                metadata={"base_url": self.base_url, "configured_model": self.model_name},
            )

        models = [m.get("name", "") for m in data.get("models", []) if isinstance(m, dict)]
        base_configured = self.model_name.split(":")[0]
        model_ready = any(
            m == self.model_name or m == f"{self.model_name}:latest" or m.startswith(f"{base_configured}:")
            for m in models
        )
        if not model_ready:
            return DependencyStatus(
                name="ollama",
                status="degraded",
                detail=(
                    f"Ollama is running at {self.base_url}, but configured model "
                    f"'{self.model_name}' was not found."
                ),
                setup_hint=f"Pull the configured model with: `ollama pull {self.model_name}`",
                metadata={
                    "base_url": self.base_url,
                    "configured_model": self.model_name,
                    "available_models": models,
                },
            )

        return DependencyStatus(
            name="ollama",
            status="connected",
            detail=f"Ollama connected at {self.base_url} with model '{self.model_name}' ready.",
            metadata={
                "base_url": self.base_url,
                "configured_model": self.model_name,
                "available_models": models,
            },
        )

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        format_json: bool = False,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": {"temperature": self.temperature},
        }
        if format_json:
            payload["format"] = "json"

        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(f"{self.base_url}/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise DependencyUnavailableError(
                f"Ollama request timed out after {self.timeout_seconds}s for model '{self.model_name}'."
            ) from exc
        except httpx.HTTPError as exc:
            raise DependencyUnavailableError(
                f"Ollama is unavailable at {self.base_url}. Start Ollama (`ollama serve`) and "
                f"pull '{self.model_name}' (`ollama pull {self.model_name}`). Details: {exc}"
            ) from exc

        if resp.status_code == 404:
            raise DependencyUnavailableError(
                f"Ollama model '{self.model_name}' is not installed. Run `ollama pull {self.model_name}`."
            )
        if resp.status_code >= 400:
            raise DependencyUnavailableError(
                f"Ollama returned HTTP {resp.status_code}: {resp.text[:250]}"
            )

        body = resp.json()
        message = body.get("message") or {}
        content = message.get("content", "")
        if not isinstance(content, str) or not content.strip():
            raise DependencyUnavailableError("Ollama returned an empty response.")
        return content
