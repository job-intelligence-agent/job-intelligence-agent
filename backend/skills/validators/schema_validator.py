"""
Schema validator — checks that agent output matches the expected structure
before it is passed downstream. Uses a lightweight schema spec, not
full JSON Schema, to avoid external dependencies.

Schema spec format:
  {
    "field_name": {"type": str|int|float|list|dict, "required": bool},
    ...
  }
"""
from typing import Any


def validate(output: Any, schema: dict) -> tuple[bool, list[str]]:
    """
    Returns (is_valid, list_of_errors).
    Empty error list means valid.
    """
    errors = []

    if not isinstance(output, dict):
        return False, [f"Output must be a dict, got {type(output).__name__}"]

    for field, spec in schema.items():
        required = spec.get("required", True)
        expected_type = spec.get("type", None)

        if field not in output:
            if required:
                errors.append(f"Missing required field: '{field}'")
            continue

        value = output[field]

        # None is allowed for optional fields
        if value is None and not required:
            continue

        if expected_type is not None and not isinstance(value, expected_type):
            errors.append(
                f"Field '{field}' expected {expected_type.__name__}, "
                f"got {type(value).__name__}"
            )

        # Range checks for numeric fields
        if isinstance(value, (int, float)):
            if "min" in spec and value < spec["min"]:
                errors.append(f"Field '{field}' value {value} below minimum {spec['min']}")
            if "max" in spec and value > spec["max"]:
                errors.append(f"Field '{field}' value {value} above maximum {spec['max']}")

        # Non-empty check for list/str fields
        if spec.get("non_empty") and isinstance(value, (list, str)) and len(value) == 0:
            if required:
                errors.append(f"Field '{field}' must not be empty")

        # Enum check
        if "enum" in spec and value not in spec["enum"]:
            errors.append(f"Field '{field}' value '{value}' not in allowed set {spec['enum']}")

    return len(errors) == 0, errors
