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
            wait=wait_exponential_jitter(initial=2, max=30),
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

    def __init__(self, api_keys: str | list[str]) -> None:
        keys = [api_keys] if isinstance(api_keys, str) else list(api_keys)
        keys = [k for k in keys if k]
        if not keys:
            raise LLMError("GOOGLE_API_KEY chưa được cấu hình — xem .env.example")
        from google import genai  # lazy import: keeps mock/test paths dependency-free
        self._keys = keys
        self._clients = [genai.Client(api_key=k) for k in keys]
        self._active = 0  # index of the key currently in use

    def _rotate(self) -> bool:
        """Advance to the next key; returns False if none left to try."""
        if self._active + 1 < len(self._clients):
            self._active += 1
            logger.warning(f"Gemini: chuyển sang API key #{self._active + 1}/{len(self._keys)}")
            return True
        return False

    async def _generate(self, prompt: str, system: str, model: str,
                        temperature: float, max_tokens: int, json_mode: bool) -> LLMResponse:
        from google.genai import types

        # Gemini 2.5 are thinking models: reasoning tokens count against
        # max_output_tokens and can truncate structured JSON before it closes.
        # For JSON extraction we disable thinking on Flash (budget 0) and cap it
        # on Pro (which requires a minimum), leaving room for the actual answer.
        thinking = None
        if json_mode:
            budget = 0 if "flash" in model else 512
            thinking = types.ThinkingConfig(thinking_budget=budget)

        config = types.GenerateContentConfig(
            system_instruction=system or None,
            temperature=temperature,
            max_output_tokens=max_tokens,
            response_mime_type="application/json" if json_mode else None,
            thinking_config=thinking,
        )
        # On a per-key quota/auth error, rotate to the backup key and retry
        # in-place (tenacity in the base class handles transient network errors).
        while True:
            try:
                result = await self._clients[self._active].aio.models.generate_content(
                    model=model, contents=prompt, config=config,
                )
                break
            except Exception as exc:
                msg = str(exc).lower()
                key_exhausted = any(k in msg for k in (
                    "quota", "resource_exhausted", "permission", "api key",
                    "invalid", "401", "403", "429"))
                if key_exhausted and self._rotate():
                    continue
                raise
        usage = getattr(result, "usage_metadata", None)
        return LLMResponse(
            text=result.text or "",
            model=model,
            input_tokens=getattr(usage, "prompt_token_count", 0) or 0,
            output_tokens=getattr(usage, "candidates_token_count", 0) or 0,
        )

    async def generate_vision(self, prompt: str, image_bytes: list[bytes],
                              model: str, mime_type: str = "image/png",
                              max_tokens: int = 8192, limiter=None) -> LLMResponse:
        """Multimodal call: text prompt + page images (used for OCR fallback)."""
        from google.genai import types

        import time as _time
        start = _time.monotonic()
        parts: list[Any] = [prompt]
        parts.extend(types.Part.from_bytes(data=b, mime_type=mime_type)
                     for b in image_bytes)
        config = types.GenerateContentConfig(
            temperature=0.0, max_output_tokens=max_tokens,
            response_mime_type="application/json",
        )
        while True:
            if limiter:
                await limiter.acquire()
            try:
                result = await self._clients[self._active].aio.models.generate_content(
                    model=model, contents=parts, config=config,
                )
                break
            except Exception as exc:
                msg = str(exc).lower()
                if any(k in msg for k in ("quota", "resource_exhausted", "429",
                                          "permission", "api key", "invalid",
                                          "401", "403")) and self._rotate():
                    continue
                raise
        usage = getattr(result, "usage_metadata", None)
        return LLMResponse(
            text=result.text or "", model=model,
            input_tokens=getattr(usage, "prompt_token_count", 0) or 0,
            output_tokens=getattr(usage, "candidates_token_count", 0) or 0,
            elapsed_seconds=_time.monotonic() - start,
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
            return GeminiProvider(settings.google_keys())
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

    @property
    def supports_vision(self) -> bool:
        return isinstance(self.provider, GeminiProvider)

    async def vision(self, prompt: str, image_bytes: list[bytes], *,
                     tier: str = "fast", mime_type: str = "image/png",
                     max_tokens: int = 8192) -> LLMResponse:
        """Multimodal OCR call. Only supported on the Gemini provider."""
        if not isinstance(self.provider, GeminiProvider):
            raise LLMError("Vision/OCR chỉ hỗ trợ với provider Gemini")
        model = self.settings.model_smart if tier == "smart" else self.settings.model_fast
        return await self.provider.generate_vision(
            prompt, image_bytes, model=model, mime_type=mime_type,
            max_tokens=max_tokens, limiter=self.limiter)


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def _repair_truncated_json(text: str) -> Optional[str]:
    """Best-effort repair of JSON truncated mid-output (thinking-model cutoff).

    Walks once, recording the last position at which the document is legally
    closeable (just after a complete value or container), then re-appends the
    open containers' closers. A truncated key or partial literal is dropped.
    """
    starts = [i for i in (text.find("{"), text.find("[")) if i != -1]
    if not starts:
        return None
    s = text[min(starts):]
    n = len(s)
    closers: list[str] = []
    in_string = escaped = False
    expect = "value"          # value | key | colon | comma
    best: Optional[tuple[int, str]] = None

    def mark(length: int) -> None:
        nonlocal best
        best = (length, "".join(reversed(closers)))

    i = 0
    while i < n:
        ch = s[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
                if expect == "value":       # a value string just completed
                    expect = "comma"
                    mark(i + 1)
                elif expect == "key":
                    expect = "colon"
            i += 1
            continue
        if ch in " \t\r\n":
            i += 1
        elif ch == '"':
            in_string = True
            i += 1
        elif ch == "{":
            closers.append("}")
            expect = "key"
            i += 1
        elif ch == "[":
            closers.append("]")
            expect = "value"
            i += 1
        elif ch in "}]":
            if closers:
                closers.pop()
            expect = "comma"
            mark(i + 1)
            i += 1
        elif ch == ":":
            expect = "value"
            i += 1
        elif ch == ",":
            expect = "key" if closers and closers[-1] == "}" else "value"
            i += 1
        else:                                # a literal: number/true/false/null
            j = i
            while j < n and (s[j].isalnum() or s[j] in ".-+"):
                j += 1
            if j < n:                        # literal is complete (delimiter follows)
                expect = "comma"
                mark(j)
            i = j if j > i else i + 1
    if best is None:
        return None
    length, tail = best
    return s[:length] + tail


def parse_json_response(text: str) -> Any:
    """Robustly parse JSON out of an LLM response (fences, prose, truncation)."""
    candidates = [text.strip()]
    fence = _JSON_FENCE_RE.search(text)
    if fence:
        candidates.insert(0, fence.group(1).strip())
    # Extract by the top-level bracket only (whichever opens first), so an inner
    # array/object isn't mistaken for the whole document.
    obj_start, arr_start = text.find("{"), text.find("[")
    top_is_array = arr_start != -1 and (obj_start == -1 or arr_start < obj_start)
    if top_is_array:
        end = text.rfind("]")
        if end > arr_start:
            candidates.append(text[arr_start:end + 1])
    else:
        end = text.rfind("}")
        if obj_start != -1 and end > obj_start:
            candidates.append(text[obj_start:end + 1])
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
    # Last resort: repair a truncated document
    repaired = _repair_truncated_json(text)
    if repaired:
        try:
            result = json.loads(repaired)
            logger.warning("JSON output bị cắt cụt — đã repair (một số trường có thể thiếu)")
            return result
        except (json.JSONDecodeError, ValueError):
            pass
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
