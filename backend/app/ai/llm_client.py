"""Provider-Independent OpenAI-Compatible LLM Client.

Communicates with any OpenAI-compatible chat completions endpoint (e.g. OpenAI,
Gemini via OpenAI compatibility layer, Groq, Ollama, vLLM, OpenRouter, LocalAI).
Enforces:
1. API key loaded strictly from application configuration.
2. Configurable base_url for provider independence.
3. Exponential backoff retry logic for 429 (rate limit) and 5xx transient failures.
4. Request timeouts and structured JSON output mode.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger("app.ai.llm_client")


# ==============================================================================
# Exceptions
# ==============================================================================
class LLMClientError(Exception):
    """Base exception for LLM client communication errors."""
    pass


class LLMAuthError(LLMClientError):
    """Authentication or invalid API key error."""
    pass


class LLMRateLimitError(LLMClientError):
    """Rate limit or quota exhaustion error (HTTP 429)."""
    pass


class LLMTimeoutError(LLMClientError):
    """Request timeout error."""
    pass


class LLMResponseFormatError(LLMClientError):
    """Failed to parse structured response from LLM."""
    pass


# ==============================================================================
# LLM Client Implementation
# ==============================================================================
class LLMClient:
    """Provider-independent HTTP client for OpenAI-compatible chat completions."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key or settings.AI_API_KEY
        self.base_url = (base_url or settings.LLM_BASE_URL).rstrip("/")
        self.model = model or settings.LLM_MODEL
        self.timeout = timeout if timeout is not None else settings.LLM_TIMEOUT_SECONDS
        self.max_retries = max_retries if max_retries is not None else settings.LLM_MAX_RETRIES
        self._external_client = http_client

    def _get_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    @staticmethod
    def _clean_json_content(content: str) -> str:
        """Strip markdown fences (```json ... ```) if returned by the LLM."""
        clean = content.strip()
        if clean.startswith("```"):
            clean = re.sub(r"^```(?:json)?\s*", "", clean, flags=re.IGNORECASE)
            clean = re.sub(r"\s*```$", "", clean)
        return clean.strip()

    async def generate_chat_completion(
        self,
        messages: list[dict[str, str]],
        json_mode: bool = True,
        temperature: float = 0.2,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send chat completion request to the OpenAI-compatible endpoint with retries.

        Args:
            messages: List of message dicts (e.g. [{"role": "system", ...}, {"role": "user", ...}]).
            json_mode: Whether to enforce JSON object response format.
            temperature: Sampling temperature (default 0.2 for deterministic explanations).
            response_format: Custom response_format parameter.

        Returns:
            Dict containing parsed JSON data (if json_mode=True) and metadata.
        """
        if not self.api_key and settings.ENVIRONMENT.lower() == "production":
            raise LLMAuthError(
                "CRITICAL SECURITY CONFIGURATION ERROR: AI_API_KEY must be configured in production."
            )

        url = f"{self.base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = response_format or {"type": "json_object"}

        headers = self._get_headers()
        attempt = 0

        while True:
            attempt += 1
            client_cm = (
                self._external_client
                if self._external_client is not None
                else httpx.AsyncClient(timeout=self.timeout)
            )

            try:
                # If managing internal client, use context manager; otherwise invoke directly
                if self._external_client is not None:
                    response = await self._external_client.post(url, json=payload, headers=headers)
                else:
                    async with client_cm as client:
                        response = await client.post(url, json=payload, headers=headers)

                # Handle HTTP Status
                if response.status_code == 200:
                    resp_data = response.json()
                    choices = resp_data.get("choices") or []
                    if not choices:
                        raise LLMResponseFormatError("LLM response returned empty choices list.")

                    raw_content = choices[0].get("message", {}).get("content", "")
                    if json_mode:
                        clean_content = self._clean_json_content(raw_content)
                        try:
                            parsed_data = json.loads(clean_content)
                        except json.JSONDecodeError as json_err:
                            raise LLMResponseFormatError(
                                f"Failed to parse LLM JSON response: {json_err}. Raw: {raw_content[:200]}"
                            ) from json_err
                        return {
                            "data": parsed_data,
                            "model": resp_data.get("model", self.model),
                            "raw_content": raw_content,
                        }

                    return {
                        "data": raw_content,
                        "model": resp_data.get("model", self.model),
                        "raw_content": raw_content,
                    }

                elif response.status_code in (401, 403):
                    raise LLMAuthError(f"LLM authentication failed (HTTP {response.status_code}): {response.text}")

                elif response.status_code == 429:
                    if attempt > self.max_retries:
                        raise LLMRateLimitError(
                            f"LLM rate limit exceeded after {self.max_retries} retries: {response.text}"
                        )
                    # Exponential backoff with jitter
                    backoff = (2 ** (attempt - 1)) + random.uniform(0.1, 0.5)
                    logger.warning("LLM rate limited (429). Retrying in %.2fs (attempt %d)...", backoff, attempt)
                    await asyncio.sleep(backoff)

                elif response.status_code >= 500:
                    if attempt > self.max_retries:
                        raise LLMClientError(
                            f"LLM server error (HTTP {response.status_code}) after {self.max_retries} retries: {response.text}"
                        )
                    backoff = (2 ** (attempt - 1)) + random.uniform(0.1, 0.5)
                    logger.warning(
                        "LLM transient error (HTTP %d). Retrying in %.2fs (attempt %d)...",
                        response.status_code,
                        backoff,
                        attempt,
                    )
                    await asyncio.sleep(backoff)

                else:
                    raise LLMClientError(f"LLM API request failed with status {response.status_code}: {response.text}")

            except httpx.TimeoutException as timeout_err:
                if attempt > self.max_retries:
                    raise LLMTimeoutError(
                        f"LLM request timed out after {self.timeout}s ({self.max_retries} retries)."
                    ) from timeout_err
                backoff = (2 ** (attempt - 1)) + 0.5
                logger.warning("LLM request timed out. Retrying in %.2fs (attempt %d)...", backoff, attempt)
                await asyncio.sleep(backoff)

            except httpx.RequestError as req_err:
                if attempt > self.max_retries:
                    raise LLMClientError(
                        f"LLM network communication failed: {req_err}"
                    ) from req_err
                backoff = (2 ** (attempt - 1)) + 0.5
                logger.warning("LLM network error: %s. Retrying in %.2fs...", req_err, backoff)
                await asyncio.sleep(backoff)
