"""
Structured JSON logger — every significant agent action logs a standard set
of fields: agent_name, operation, source, duration_ms, tokens_used,
tokens_cost_usd, status, error.
"""
import json
import logging
import time
from contextlib import contextmanager
from typing import Any, Optional

import structlog
from config import settings

# ---------------------------------------------------------------------------
# One-time structlog configuration
# ---------------------------------------------------------------------------

def _admin_buffer_processor(logger: Any, method: str, event_dict: dict) -> dict:
    """Push every log entry into the admin in-memory buffer for the SSE stream."""
    try:
        from api.routes.admin import append_log
        append_log(dict(event_dict))
    except Exception:
        pass
    return event_dict


def _configure():
    level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)

    logging.basicConfig(
        format="%(message)s",
        level=level,
    )

    structlog.configure(
        processors=[
            structlog.stdlib.add_log_level,
            structlog.stdlib.add_logger_name,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            _admin_buffer_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


_configure()


# ---------------------------------------------------------------------------
# Public factory
# ---------------------------------------------------------------------------

def get_logger(name: str) -> structlog.BoundLogger:
    return structlog.get_logger(name)


# ---------------------------------------------------------------------------
# Operation timer — context manager for timed, structured log entries
# ---------------------------------------------------------------------------

@contextmanager
def timed_operation(
    logger: structlog.BoundLogger,
    operation: str,
    agent_name: str,
    source: Optional[str] = None,
    **extra: Any,
):
    """
    Usage:
        with timed_operation(log, "scrape_jobs", "scraper", source="greenhouse") as ctx:
            jobs = await scraper.fetch(...)
            ctx["tokens_used"] = 0
    Emits INFO on success, ERROR on exception — always includes duration_ms.
    """
    ctx: dict[str, Any] = {}
    start = time.monotonic()
    try:
        yield ctx
        duration_ms = int((time.monotonic() - start) * 1000)
        logger.info(
            operation,
            agent_name=agent_name,
            source=source,
            duration_ms=duration_ms,
            status="ok",
            tokens_used=ctx.get("tokens_used"),
            tokens_cost_usd=ctx.get("tokens_cost_usd"),
            **extra,
        )
    except Exception as exc:
        duration_ms = int((time.monotonic() - start) * 1000)
        logger.error(
            operation,
            agent_name=agent_name,
            source=source,
            duration_ms=duration_ms,
            status="error",
            error=str(exc),
            **extra,
        )
        raise
