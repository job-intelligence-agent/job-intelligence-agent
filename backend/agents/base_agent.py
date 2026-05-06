"""
Base agent — every agent inherits from this.

Contract:
  1. __init__() loads skill from registry. Hard-stop if skill missing.
  2. preflight() called before every major operation. Hard-stop on PreflightResult.go=False.
  3. validate() called after every LLM response. Raises on invalid output.
  4. llm_call() handles OpenRouter HTTP, key rotation, token tracking, retry on failure.

No agent does any work before its skill is loaded and preflight is green.
"""
import json
import time
import asyncio
from abc import ABC, abstractmethod
from typing import Any, Optional

import httpx

from skills.registry import SkillRegistry
from skills.base_skill import BaseSkill, PreflightResult, ValidationResult
from services.key_vault import get_vault
from services.logger import get_logger, timed_operation
from config import settings

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MAX_LLM_RETRIES = 3
RETRY_BACKOFF_BASE = 2  # seconds


class AgentError(Exception):
    """Raised when an agent cannot proceed due to a hard-stop condition."""


class ValidationError(Exception):
    """Raised when LLM output fails skill validation."""


class BaseAgent(ABC):
    agent_name: str = ""

    def __init__(self):
        if not self.agent_name:
            raise RuntimeError(
                f"{self.__class__.__name__} must set agent_name class attribute"
            )

        # Hard-stop if skill cannot be loaded — no skill, no work
        try:
            self.skill: BaseSkill = SkillRegistry.load(self.agent_name)
        except RuntimeError as e:
            raise AgentError(
                f"[{self.agent_name}] Cannot start — skill failed to load: {e}"
            ) from e

        self.logger = get_logger(self.agent_name)
        self._total_tokens_used: int = 0
        self._total_cost_usd: float = 0.0

    # ------------------------------------------------------------------
    # Preflight — must be called before every major operation
    # ------------------------------------------------------------------

    def preflight(self, operation: str, context: dict) -> PreflightResult:
        """
        Call skill.preflight_check(). Hard-stop if go=False.
        Log cautions but allow execution to continue.
        """
        result = self.skill.preflight_check(operation, context)

        if not result.go:
            self.logger.error(
                "preflight_blocked",
                agent=self.agent_name,
                operation=operation,
                reason=result.reason,
            )
            raise AgentError(
                f"[{self.agent_name}] preflight blocked for '{operation}': {result.reason}"
            )

        if result.caution:
            for note in result.notes:
                self.logger.warning(
                    "preflight_caution",
                    agent=self.agent_name,
                    operation=operation,
                    note=note,
                )

        return result

    # ------------------------------------------------------------------
    # Validate — must be called after every LLM response
    # ------------------------------------------------------------------

    def validate(self, output: Any, source_text: str = "") -> ValidationResult:
        """
        Call skill.validate_output(). Raises ValidationError if invalid.
        Logs warnings for low-confidence fields.
        """
        result = self.skill.validate_output(output, source_text)

        if not result.valid:
            self.logger.error(
                "output_validation_failed",
                agent=self.agent_name,
                errors=result.errors,
            )
            raise ValidationError(
                f"[{self.agent_name}] output validation failed: {result.errors}"
            )

        for warning in result.warnings:
            self.logger.warning(
                "output_validation_warning",
                agent=self.agent_name,
                warning=warning,
            )

        if result.low_confidence_fields:
            self.logger.warning(
                "low_confidence_fields",
                agent=self.agent_name,
                fields=result.low_confidence_fields,
            )

        return result

    # ------------------------------------------------------------------
    # LLM call — OpenRouter, key rotation, retry, token tracking
    # ------------------------------------------------------------------

    async def llm_call(
        self,
        messages: list[dict],
        operation: str,
        model: Optional[str] = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        role: str = "jd_extractor",
        response_format: Optional[dict] = None,
    ) -> tuple[str, int]:
        """
        Call the OpenRouter API. Returns (response_text, tokens_used).

        - Rotates keys on 402 (credit exhausted)
        - Retries on 429 / 5xx with exponential backoff
        - Tracks cumulative token usage
        - Never raises on key exhaustion — raises AgentError with clear message
        """
        model = model or settings.LLM_MODEL
        vault = get_vault()

        for attempt in range(1, MAX_LLM_RETRIES + 1):
            if not vault.available:
                raise AgentError(
                    f"[{self.agent_name}] All API keys exhausted — cannot call LLM"
                )

            api_key = vault.get_key(role)

            payload: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
            if response_format:
                payload["response_format"] = response_format

            start = time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=60.0) as client:
                    response = await client.post(
                        f"{OPENROUTER_BASE_URL}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                            "HTTP-Referer": "https://github.com/job-intelligence-agent",
                            "X-Title": "Job Intelligence Agent",
                        },
                        json=payload,
                    )

                duration_ms = int((time.monotonic() - start) * 1000)

                # Credit exhausted — mark key and retry with next
                if response.status_code == 402:
                    vault.mark_exhausted(api_key)
                    self.logger.warning(
                        "llm_key_exhausted",
                        agent=self.agent_name,
                        operation=operation,
                        attempt=attempt,
                    )
                    continue

                # Rate limited — backoff and retry
                if response.status_code == 429:
                    wait = RETRY_BACKOFF_BASE ** attempt
                    self.logger.warning(
                        "llm_rate_limited",
                        agent=self.agent_name,
                        operation=operation,
                        wait_seconds=wait,
                        attempt=attempt,
                    )
                    await asyncio.sleep(wait)
                    continue

                # Server error — backoff and retry
                if response.status_code >= 500:
                    wait = RETRY_BACKOFF_BASE ** attempt
                    self.logger.warning(
                        "llm_server_error",
                        agent=self.agent_name,
                        operation=operation,
                        status=response.status_code,
                        wait_seconds=wait,
                        attempt=attempt,
                    )
                    await asyncio.sleep(wait)
                    continue

                response.raise_for_status()
                data = response.json()

                content = data["choices"][0]["message"]["content"]
                usage = data.get("usage", {})
                tokens_used = usage.get("total_tokens", 0)
                cost_usd = self._estimate_cost(tokens_used, model)

                self._total_tokens_used += tokens_used
                self._total_cost_usd += cost_usd

                self.logger.info(
                    "llm_call",
                    agent=self.agent_name,
                    operation=operation,
                    model=model,
                    duration_ms=duration_ms,
                    tokens_used=tokens_used,
                    tokens_cost_usd=cost_usd,
                    attempt=attempt,
                    status="ok",
                )

                return content, tokens_used

            except httpx.TimeoutException:
                wait = RETRY_BACKOFF_BASE ** attempt
                self.logger.warning(
                    "llm_timeout",
                    agent=self.agent_name,
                    operation=operation,
                    wait_seconds=wait,
                    attempt=attempt,
                )
                await asyncio.sleep(wait)
                continue

            except httpx.HTTPStatusError as e:
                self.logger.error(
                    "llm_http_error",
                    agent=self.agent_name,
                    operation=operation,
                    status=e.response.status_code,
                    error=str(e),
                )
                raise AgentError(f"LLM HTTP error on '{operation}': {e}") from e

        raise AgentError(
            f"[{self.agent_name}] LLM call '{operation}' failed after "
            f"{MAX_LLM_RETRIES} attempts"
        )

    # ------------------------------------------------------------------
    # JSON parsing helper — LLMs sometimes wrap JSON in markdown fences
    # ------------------------------------------------------------------

    @staticmethod
    def parse_json(text: str) -> Any:
        """Strip markdown fences and parse JSON from LLM response."""
        text = text.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            # Drop opening fence (```json or ```) and closing fence (```)
            inner = [
                l for l in lines[1:]
                if not l.strip().startswith("```")
            ]
            text = "\n".join(inner).strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise ValidationError(f"LLM returned non-JSON response: {e}\nRaw: {text[:200]}")

    # ------------------------------------------------------------------
    # Token cost estimation (used for tracking, not billing)
    # ------------------------------------------------------------------

    @staticmethod
    def _estimate_cost(tokens: int, model: str) -> float:
        from services.token_estimator import COST_PER_1K_TOKENS
        rate = COST_PER_1K_TOKENS.get(model, COST_PER_1K_TOKENS["default"])
        return round((tokens / 1000) * rate, 6)

    # ------------------------------------------------------------------
    # Usage summary
    # ------------------------------------------------------------------

    @property
    def usage(self) -> dict:
        return {
            "agent": self.agent_name,
            "total_tokens": self._total_tokens_used,
            "total_cost_usd": round(self._total_cost_usd, 6),
        }

    # ------------------------------------------------------------------
    # Abstract run — every agent implements its own
    # ------------------------------------------------------------------

    @abstractmethod
    async def run(self, *args, **kwargs) -> Any:
        """Main entry point for the agent. Must call preflight() before work."""
