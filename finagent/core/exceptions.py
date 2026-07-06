"""Typed exceptions. Agents catch these and degrade gracefully — a failed agent
must never crash the whole pipeline (design rule, Section: NOTES/Quy tắc code)."""

from __future__ import annotations


class FinAgentError(Exception):
    """Base class for all FinAgent errors."""


class DocumentError(FinAgentError):
    """Unreadable / unsupported / corrupt input document."""


class ExtractionError(FinAgentError):
    """Could not extract the minimum required financial data."""


class LLMError(FinAgentError):
    """LLM provider failure after retries (quota, network, malformed output)."""


class LLMOutputParseError(LLMError):
    """LLM returned output that could not be parsed into the expected schema."""


class ValidationFailure(FinAgentError):
    """Validator agent found critical, non-recoverable inconsistencies."""


class CalculationError(FinAgentError):
    """Deterministic calculator received invalid inputs (e.g. zero denominator)."""
