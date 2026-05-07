"""
Package-registry signal — npm + PyPI download counts for library-named skills.

Sources:
  - npm: https://api.npmjs.org/downloads/range/{from}:{to}/{package}
  - PyPI: https://pypistats.org/api/packages/{package}/recent

Why this signal:
  - For skills that map to a specific package (e.g. "langchain", "fastapi",
    "react", "torch"), download counts are the most concrete adoption metric
    we can pull. People who download a package are using it.
  - Free, official-ish (pypistats wraps the official PyPI BigQuery dataset).

Caveats:
  - Many skills aren't library-tied (e.g. "incident response", "compliance")
    — we return zero for those. That's truthful.
  - Skill-name → package-name mapping is curated. We only return data when
    the skill is in our SKILL_TO_PACKAGE map; otherwise we return empty.
"""
from __future__ import annotations

import asyncio
import datetime
import time
from typing import Any

import httpx

from services.external_signals.cache import get_or_fetch
from services.logger import get_logger

logger = get_logger("external_signals.package_registries")

# pypistats throttles concurrent calls (429). Process-wide pacing keeps us
# under the wall: serial calls with a small delay between each. The 24h
# cache means this only matters on cold start.
_REGISTRY_LOCK = asyncio.Lock()
_LAST_CALL_AT: float = 0.0
_MIN_GAP_SECONDS = 0.6

# Curated skill → package mappings. Add as needed; missing entries return
# empty (no false positives from name collisions like "rust" → some random pkg).
SKILL_TO_NPM: dict[str, str] = {
    "react": "react",
    "vue": "vue",
    "angular": "@angular/core",
    "typescript": "typescript",
    "next.js": "next",
    "nextjs": "next",
    "express": "express",
    "node.js": "node",
    "graphql": "graphql",
    "tailwind": "tailwindcss",
    "vite": "vite",
}

SKILL_TO_PYPI: dict[str, str] = {
    # Frameworks
    "django": "django",
    "fastapi": "fastapi",
    "flask": "flask",
    # Data / ML
    "pandas": "pandas",
    "numpy": "numpy",
    "scikit-learn": "scikit-learn",
    "machine learning": "scikit-learn",   # generic ML proxy
    "ml": "scikit-learn",
    "tensorflow": "tensorflow",
    "pytorch": "torch",
    "torch": "torch",
    "transformers": "transformers",
    "huggingface": "transformers",
    "spacy": "spacy",
    "nlp": "spacy",                       # generic NLP proxy
    # AI / LLM
    "langchain": "langchain",
    "openai": "openai",
    "anthropic": "anthropic",
    "llm": "langchain",                   # langchain is the broadest LLM-ecosystem proxy
    "llms": "langchain",
    "generative ai": "langchain",
    "rag": "langchain",
    # Observability / DevOps
    "datadog": "datadog",
    "prometheus": "prometheus-client",
    "observability": "opentelemetry-api", # OTel is the open-standard observability proxy
    "opentelemetry": "opentelemetry-api",
    # Web / HTTP
    "celery": "celery",
    "sqlalchemy": "sqlalchemy",
    "pydantic": "pydantic",
    "playwright": "playwright",
    "scrapy": "scrapy",
    # Cloud
    "boto3": "boto3",
    "aws": "boto3",                       # boto3 is the de-facto AWS SDK signal
    "ansible": "ansible",
    # Security
    "cryptography": "cryptography",
}

_USER_AGENT = "JIA/1.0 (job-intelligence-agent)"


async def fetch_skill_signal(skill: str) -> dict[str, Any]:
    """Combined npm + PyPI signal for a skill, if mappable."""
    return await get_or_fetch(
        source="package_registries",
        key=skill.lower(),
        fetcher=lambda: _fetch(skill),
        ttl_hours=24.0,
        fail_value={
            "skill": skill, "source": "package_registries",
            "npm_weekly_downloads": None, "pypi_weekly_downloads": None,
            "registry": None, "error": "fetch_failed",
        },
    )


async def _fetch(skill: str) -> dict[str, Any]:
    key = skill.lower().strip()
    npm_pkg = SKILL_TO_NPM.get(key)
    pypi_pkg = SKILL_TO_PYPI.get(key)

    if not npm_pkg and not pypi_pkg:
        return {
            "skill": skill, "source": "package_registries",
            "npm_weekly_downloads": None, "pypi_weekly_downloads": None,
            "registry": None, "note": "skill not mapped to a package",
        }

    npm_count: int | None = None
    pypi_count: int | None = None

    today = datetime.date.today()
    last_week = (today - datetime.timedelta(days=7)).isoformat()
    today_iso = today.isoformat()

    async def _paced_get(client: httpx.AsyncClient, url: str) -> httpx.Response | None:
        global _LAST_CALL_AT
        async with _REGISTRY_LOCK:
            wait = (_LAST_CALL_AT + _MIN_GAP_SECONDS) - time.time()
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                r = await client.get(url, headers={"User-Agent": _USER_AGENT})
            finally:
                _LAST_CALL_AT = time.time()
            return r

    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
        if npm_pkg:
            try:
                url = f"https://api.npmjs.org/downloads/range/{last_week}:{today_iso}/{npm_pkg}"
                r = await _paced_get(client, url)
                if r and r.status_code == 200:
                    data = r.json()
                    daily = data.get("downloads", []) or []
                    npm_count = sum(d.get("downloads", 0) for d in daily)
            except Exception as e:
                logger.debug("npm_fetch_failed", pkg=npm_pkg, error=str(e))

        if pypi_pkg:
            try:
                url = f"https://pypistats.org/api/packages/{pypi_pkg}/recent"
                r = await _paced_get(client, url)
                if r and r.status_code == 200:
                    data = r.json()
                    pypi_count = (data.get("data") or {}).get("last_week")
            except Exception as e:
                logger.debug("pypi_fetch_failed", pkg=pypi_pkg, error=str(e))

    registry = "both" if (npm_count and pypi_count) else (
        "npm" if npm_count else "pypi" if pypi_count else None
    )

    # `total` exposes the aggregate weekly downloads so the UI/aggregator's
    # uniform "total" extractor displays a real number instead of 0.
    total = (npm_count or 0) + (pypi_count or 0)

    return {
        "skill": skill,
        "source": "package_registries",
        "npm_package": npm_pkg,
        "pypi_package": pypi_pkg,
        "npm_weekly_downloads": npm_count,
        "pypi_weekly_downloads": pypi_count,
        "registry": registry,
        "total": total,
    }
