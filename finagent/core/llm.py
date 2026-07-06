"""Provider-agnostic LLM layer.

Design goals:
- Swap providers/models via .env only (Gemini 1.5 in the original design is
  already retired — this layer exists so that never breaks us again).
- Free-tier friendly: global requests-per-minute limiter shared by all agents,
  exponential-backoff retry on quota errors (tenacity).
- Every call records token usage into the workflow state for cost reporting.
- MockProvider allows the full pipeline (and pytest) to run offline at $0.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Optional

from loguru import logger
from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from finagent.core.config import get_settings
from finagent.core.exceptions import LLMError, LLMOutputParseError


@dataclass
class LLMResponse:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    elapsed_seconds: float = 0.0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def usage_record(self, agent: str) -> dict:
        return {
            "agent": agent,
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "elapsed_seconds": round(self.elapsed_seconds, 2),
        }


class RateLimiter:
    """Sliding-window RPM limiter shared across all concurrent agents."""

    def __init__(self, rpm: int) -> None:
        self.rpm = max(1, rpm)
        self._stamps: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                while self._stamps and now - self._stamps[0] > 60:
                    self._stamps.popleft()
                if len(self._stamps) < self.rpm:
                    self._stamps.append(now)
                    return
                wait_for = 60 - (now - self._stamps[0]) + 0.05
            logger.debug(f"Rate limit: waiting {wait_for:.1f}s")
            await asyncio.sleep(wait_for)


def _is_retryable(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return any(k in msg for k in ("429", "quota", "rate", "resource_exhausted",
                                  "503", "500", "unavailable", "timeout", "deadline"))


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def _generate(self, prompt: str, system: str, model: str,
                        temperature: float, max_tokens: int, json_mode: bool) -> LLMResponse:
        ...

    async def generate(
        self,
        prompt: str,
        system: str = "",
        model: str = "",
        temperature: float = 0.2,
        max_tokens: int = 4096,
        json_mode: bool = False,
        limiter: Optional[RateLimiter] = None,
    ) -> LLMResponse:
        settings = get_settings()
        model = model or settings.model_fast
        start = time.monotonic()
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(settings.llm_max_retries),
            wait=wait_exponential_jitter(initial=2, max=60),
            retry=retry_if_exception(_is_retryable),
            reraise=True,
        ):
            with attempt:
                if limiter:
                    await limiter.acquire()
                response = await self._generate(prompt, system, model,
                                                temperature, max_tokens, json_mode)
                response.elapsed_seconds = time.monotonic() - start
                return response
        raise LLMError("unreachable")  # pragma: no cover


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise LLMError("GOOGLE_API_KEY chưa được cấu hình — xem .env.example")
        from google import genai  # lazy import: keeps mock/test paths dependency-free
        self._client = genai.Client(api_key=api_key)

    async def _generate(self, prompt: str, system: str, model: str,
                        temperature: float, max_tokens: int, json_mode: bool) -> LLMResponse:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system or None,
            temperature=temperature,
            max_output_tokens=max_tokens,
            response_mime_type="application/json" if json_mode else None,
        )
        result = await self._client.aio.models.generate_content(
            model=model, contents=prompt, config=config,
        )
        usage = getattr(result, "usage_metadata", None)
        return LLMResponse(
            text=result.text or "",
            model=model,
            input_tokens=getattr(usage, "prompt_token_count", 0) or 0,
            output_tokens=getattr(usage, "candidates_token_count", 0) or 0,
        )


class GroqProvider(LLMProvider):
    name = "groq"
    DEFAULT_MODEL = "llama-3.3-70b-versatile"

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise LLMError("GROQ_API_KEY chưa được cấu hình")
        from groq import AsyncGroq
        self._client = AsyncGroq(api_key=api_key)

    async def _generate(self, prompt: str, system: str, model: str,
                        temperature: float, max_tokens: int, json_mode: bool) -> LLMResponse:
        if model.startswith("gemini"):
            model = self.DEFAULT_MODEL
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        kwargs: dict[str, Any] = {}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        result = await self._client.chat.completions.create(
            model=model, messages=messages, temperature=temperature,
            max_tokens=max_tokens, **kwargs,
        )
        usage = result.usage
        return LLMResponse(
            text=result.choices[0].message.content or "",
            model=model,
            input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(usage, "completion_tokens", 0) or 0,
        )


class MockProvider(LLMProvider):
    """Offline provider: deterministic canned answers for tests & $0 dev runs.

    Register exact responses with `respond_with`, or rely on the generic
    fallback (empty JSON object / filler narrative) — every agent is written
    to degrade gracefully on minimal responses.
    """

    name = "mock"

    def __init__(self) -> None:
        self._rules: list[tuple[str, str]] = []  # (substring of prompt/system, response)
        self.calls: list[dict] = []

    def respond_with(self, when_contains: str, response: str | dict) -> None:
        text = response if isinstance(response, str) else json.dumps(response, ensure_ascii=False)
        self._rules.append((when_contains, text))

    async def _generate(self, prompt: str, system: str, model: str,
                        temperature: float, max_tokens: int, json_mode: bool) -> LLMResponse:
        self.calls.append({"prompt": prompt[:200], "system": system[:100],
                           "json_mode": json_mode})
        haystack = system + "\n" + prompt
        for needle, response in self._rules:
            if needle in haystack:
                return LLMResponse(text=response, model="mock")
        if json_mode:
            return LLMResponse(text="{}", model="mock")
        filler = ("Đây là nội dung phân tích mẫu được sinh bởi MockProvider phục vụ "
                  "kiểm thử pipeline; không chứa nhận định tài chính thực tế. ")
        return LLMResponse(text=filler * 40, model="mock")


class LLMClient:
    """Facade used by agents: provider + shared limiter + fallback chain."""

    def __init__(self) -> None:
        settings = get_settings()
        self.settings = settings
        self.limiter = RateLimiter(settings.llm_rpm)
        self.provider = self._build(settings.llm_provider)
        self.fallback: Optional[LLMProvider] = None
        if settings.llm_provider == "gemini" and settings.groq_api_key:
            self.fallback = GroqProvider(settings.groq_api_key)

    def _build(self, name: str) -> LLMProvider:
        settings = self.settings
        if name == "gemini":
            return GeminiProvider(settings.google_api_key)
        if name == "groq":
            return GroqProvider(settings.groq_api_key)
        if name == "mock":
            return MockProvider()
        raise LLMError(f"Unknown provider: {name}")

    async def generate(self, prompt: str, *, system: str = "", tier: str = "fast",
                       temperature: float = 0.2, max_tokens: int = 4096,
                       json_mode: bool = False) -> LLMResponse:
        model = self.settings.model_smart if tier == "smart" else self.settings.model_fast
        try:
            return await self.provider.generate(
                prompt, system=system, model=model, temperature=temperature,
                max_tokens=max_tokens, json_mode=json_mode, limiter=self.limiter,
            )
        except Exception as exc:
            if self.fallback is not None:
                logger.warning(f"{self.provider.name} failed ({exc}); falling back to {self.fallback.name}")
                return await self.fallback.generate(
                    prompt, system=system, model=model, temperature=temperature,
                    max_tokens=max_tokens, json_mode=json_mode, limiter=self.limiter,
                )
            raise LLMError(str(exc)) from exc


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def parse_json_response(text: str) -> Any:
    """Robustly parse JSON out of an LLM response (fences, prose wrapping)."""
    candidates = [text.strip()]
    fence = _JSON_FENCE_RE.search(text)
    if fence:
        candidates.insert(0, fence.group(1).strip())
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    start, end = text.find("["), text.rfind("]")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
    raise LLMOutputParseError(f"Không parse được JSON từ output LLM: {text[:300]}...")


_client: Optional[LLMClient] = None


def get_llm() -> LLMClient:
    global _client
    if _client is None:
        _client = LLMClient()
    return _client


def reset_llm() -> None:
    """Testing hook."""
    global _client
    _client = None
