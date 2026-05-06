from abc import ABC, abstractmethod
from typing import Any


class BaseSkill(ABC):
    name: str = ""

    @abstractmethod
    def preflight_check(self, operation: str, context: dict) -> dict:
        """Return {"go": True} or {"go": False, "reason": str} or {"go": "caution", "note": str}."""

    @abstractmethod
    def validate_output(self, output: Any) -> dict:
        """Return {"valid": True} or {"valid": False, "errors": list}."""
