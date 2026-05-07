"""
Shared pytest fixtures for JIA's backend test suite.

Tests are organised under tests/unit/ for fast-feedback unit tests that
exercise pure logic (math, parsing, classification). Integration tests
that touch the database or external services should go under tests/integration/.

Network and LLM calls must be mocked. Set OPENROUTER_API_KEYS to a stub
value in your environment when running locally; CI does this automatically.
"""
import os
import sys
from pathlib import Path

# Make sure the backend package is importable when tests are run from
# the repo root or from backend/ directly.
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

# Stub env so settings imports don't blow up.
os.environ.setdefault("OPENROUTER_API_KEYS", "sk-or-test-stub")
os.environ.setdefault("LLM_MODEL", "openai/gpt-4o-mini")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
# Disable human pacing in tests so jitter / robots checks don't slow them down
os.environ.setdefault("JIA_HUMAN_PACING", "0")
