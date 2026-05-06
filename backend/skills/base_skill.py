"""
Abstract base for all skill definitions.

Every skill must implement five mandatory sections:
  1. responsibility_manifest  — what this agent owns / does NOT own
  2. risk_register            — known failure modes + handlers
  3. preflight_check()        — go / caution / stop before any operation
  4. validate_output()        — output contract enforcement
  5. confidence_thresholds    — per-field minimum confidence scores
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class PreflightResult:
    go: bool
    caution: bool = False
    reason: str = ""
    notes: list[str] = field(default_factory=list)

    @classmethod
    def green(cls) -> "PreflightResult":
        return cls(go=True)

    @classmethod
    def stop(cls, reason: str) -> "PreflightResult":
        return cls(go=False, reason=reason)

    @classmethod
    def warn(cls, note: str) -> "PreflightResult":
        return cls(go=True, caution=True, notes=[note])


@dataclass
class ValidationResult:
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    low_confidence_fields: list[str] = field(default_factory=list)

    @classmethod
    def ok(cls) -> "ValidationResult":
        return cls(valid=True)

    @classmethod
    def fail(cls, *errors: str) -> "ValidationResult":
        return cls(valid=False, errors=list(errors))


class BaseSkill(ABC):
    """
    All agents load their skill before doing any work.
    Constructor hard-stops if skill cannot be loaded.
    preflight_check() called before every major operation.
    validate_output() called after every LLM response.
    """

    name: str = ""

    # ------------------------------------------------------------------
    # Section 1 — Responsibility manifest (must be defined per skill)
    # ------------------------------------------------------------------

    @property
    @abstractmethod
    def owns(self) -> list[str]:
        """Tasks this agent is responsible for."""

    @property
    @abstractmethod
    def does_not_own(self) -> list[str]:
        """Tasks this agent must refuse and route back to orchestrator."""

    # ------------------------------------------------------------------
    # Section 2 — Risk register (must be defined per skill)
    # ------------------------------------------------------------------

    @property
    @abstractmethod
    def risk_register(self) -> list[dict]:
        """
        List of dicts:
          {"risk": str, "severity": high|medium|low, "handler": str}
        """

    # ------------------------------------------------------------------
    # Section 4 — Output contract (must be defined per skill)
    # ------------------------------------------------------------------

    @property
    @abstractmethod
    def output_schema(self) -> dict:
        """
        JSON-schema-lite description of expected output.
        Used by schema_validator.
        """

    # ------------------------------------------------------------------
    # Section 5 — Confidence thresholds (must be defined per skill)
    # ------------------------------------------------------------------

    @property
    @abstractmethod
    def confidence_thresholds(self) -> dict[str, float]:
        """
        Map of field_name → minimum acceptable confidence (0.0–1.0).
        Fields below threshold are flagged, never silently passed.
        """

    # ------------------------------------------------------------------
    # Section 3 + runtime — Preflight and validation (implemented per skill)
    # ------------------------------------------------------------------

    @abstractmethod
    def preflight_check(self, operation: str, context: dict) -> PreflightResult:
        """
        Called before every major operation.
        Returns PreflightResult: green / warn / stop.
        """

    @abstractmethod
    def validate_output(self, output: Any, source_text: str = "") -> ValidationResult:
        """
        Called after every LLM response.
        source_text: raw input given to LLM — used by hallucination guard.
        """
