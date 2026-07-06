"""Base class for every agent.

Contract (design NOTES): an agent must (1) return AgentOutput with a
reasoning_chain, (2) never crash the pipeline — failures are captured into
status="failed", (3) log timing and token usage.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any

from loguru import logger

from finagent.core.llm import LLMClient, get_llm, parse_json_response
from finagent.core.state import AgentOutput, FinAgentState


class BaseAgent(ABC):
    name: str = "base"
    tier: str = "fast"            # fast | smart — model tier for this agent
    temperature: float = 0.2
    max_tokens: int = 4096

    def __init__(self, llm: LLMClient | None = None) -> None:
        self._llm = llm

    @property
    def llm(self) -> LLMClient:
        if self._llm is None:
            self._llm = get_llm()
        return self._llm

    @abstractmethod
    async def _run(self, state: FinAgentState, output: AgentOutput) -> None:
        """Populate `output.data`; raise to signal failure."""

    async def run(self, state: FinAgentState) -> AgentOutput:
        start = time.monotonic()
        output = AgentOutput(agent_name=self.name)
        try:
            await self._run(state, output)
            if output.status == "success" and not output.confidence_score:
                output.confidence_score = 0.7
        except Exception as exc:
            logger.exception(f"Agent {self.name} failed")
            output.status = "failed"
            output.flags.append(f"exception: {exc}")
            output.confidence_score = 0.0
        output.processing_time_seconds = round(time.monotonic() - start, 2)
        logger.info(f"Agent {self.name}: {output.status} in {output.processing_time_seconds}s "
                    f"({output.token_count} tokens)")
        return output

    async def ask_json(self, prompt: str, system: str, output: AgentOutput,
                       temperature: float | None = None,
                       max_tokens: int | None = None) -> Any:
        """LLM call expecting JSON; tracks tokens on the AgentOutput."""
        response = await self.llm.generate(
            prompt, system=system, tier=self.tier,
            temperature=self.temperature if temperature is None else temperature,
            max_tokens=self.max_tokens if max_tokens is None else max_tokens,
            json_mode=True,
        )
        output.token_count += response.total_tokens
        return parse_json_response(response.text)

    async def ask_text(self, prompt: str, system: str, output: AgentOutput,
                       temperature: float | None = None,
                       max_tokens: int | None = None) -> str:
        response = await self.llm.generate(
            prompt, system=system, tier=self.tier,
            temperature=self.temperature if temperature is None else temperature,
            max_tokens=self.max_tokens if max_tokens is None else max_tokens,
        )
        output.token_count += response.total_tokens
        return response.text
