"""
Token estimator — pre-flight cost calculation shown to user before scan confirms.
Hard spend cap enforced: scan rejected if estimate exceeds configured cap.
Post-scan: actual vs estimated logged for calibration.

Token counts are conservative estimates — better to over-estimate than surprise.
"""
from dataclasses import dataclass
from typing import Optional

from config import settings
from services.logger import get_logger

logger = get_logger("token_estimator")

# ---------------------------------------------------------------------------
# Per-operation token budgets (input + output combined, conservative)
# ---------------------------------------------------------------------------

# Resume parse: one call, permanent cache after first parse
RESUME_PARSE_TOKENS = 1_200       # ~800 resume + 400 structured output

# Per job description: extraction of requirements
JD_EXTRACTION_TOKENS = 700        # ~500 JD text + 200 structured output

# Displacement scoring: one call per unique skill, 30-day cache
DISPLACEMENT_PER_SKILL_TOKENS = 300

# Gap analysis: one call over the full frequency set
GAP_ANALYSIS_TOKENS = 1_500

# Report assembly: one call over all results
REPORT_ASSEMBLY_TOKENS = 1_000

# Estimated unique skills per scan tier
UNIQUE_SKILLS_BY_TIER = {20: 25, 50: 40, 100: 55}

# Seconds per job (scrape + extract)
SECONDS_PER_JOB = 18

# OpenRouter pricing (gpt-4o-mini as default, per 1K tokens, blended input+output)
COST_PER_1K_TOKENS: dict[str, float] = {
    "openai/gpt-4o-mini": 0.00020,
    "openai/gpt-4o": 0.00750,
    "anthropic/claude-haiku-4-5": 0.00025,
    "anthropic/claude-sonnet-4-6": 0.00300,
    "default": 0.00020,
}


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class EstimateResult:
    tier: int
    tokens_resume: int
    tokens_jd_extraction: int
    tokens_displacement: int
    tokens_gap_and_report: int
    tokens_estimated: int
    cost_usd_estimated: float
    time_minutes_estimated: float
    within_cap: bool
    cap_usd: float
    model: str
    breakdown: dict


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def estimate(
    tier: int,
    resume_length_chars: int = 3_500,
    model: Optional[str] = None,
    force_resume_parse: bool = False,
) -> EstimateResult:
    """
    Calculate pre-flight token + cost + time estimate for a scan.

    Args:
        tier:                 Number of jobs to scan (20, 50, 100)
        resume_length_chars:  Character count of raw resume text
        model:                OpenRouter model identifier (default: from config)
        force_resume_parse:   True if resume isn't cached (first upload or new version)
    """
    if tier not in (20, 50, 100):
        raise ValueError(f"Invalid tier {tier}. Must be 20, 50, or 100.")

    model = model or settings.LLM_MODEL
    cost_per_1k = COST_PER_1K_TOKENS.get(model, COST_PER_1K_TOKENS["default"])

    # Resume parse — only charged if not cached
    tokens_resume = RESUME_PARSE_TOKENS if force_resume_parse else 0

    # JD extraction — one call per job
    tokens_jd = tier * JD_EXTRACTION_TOKENS

    # Displacement scoring — one call per unique skill (cached results skipped;
    # we assume 50% cache hit rate on non-first scans to be conservative)
    unique_skills = UNIQUE_SKILLS_BY_TIER[tier]
    tokens_displacement = unique_skills * DISPLACEMENT_PER_SKILL_TOKENS

    # Gap analysis + report
    tokens_gap_report = GAP_ANALYSIS_TOKENS + REPORT_ASSEMBLY_TOKENS

    tokens_estimated = tokens_resume + tokens_jd + tokens_displacement + tokens_gap_report
    cost_usd = round((tokens_estimated / 1_000) * cost_per_1k, 4)
    time_minutes = round((tier * SECONDS_PER_JOB) / 60, 1)

    cap = settings.SCAN_SPEND_CAP_USD
    within_cap = cost_usd <= cap

    result = EstimateResult(
        tier=tier,
        tokens_resume=tokens_resume,
        tokens_jd_extraction=tokens_jd,
        tokens_displacement=tokens_displacement,
        tokens_gap_and_report=tokens_gap_report,
        tokens_estimated=tokens_estimated,
        cost_usd_estimated=cost_usd,
        time_minutes_estimated=time_minutes,
        within_cap=within_cap,
        cap_usd=cap,
        model=model,
        breakdown={
            "resume_parse": tokens_resume,
            "jd_extraction": tokens_jd,
            "displacement_scoring": tokens_displacement,
            "gap_and_report": tokens_gap_report,
        },
    )

    logger.info(
        "scan_estimated",
        tier=tier,
        tokens_total=tokens_estimated,
        cost_usd=cost_usd,
        time_minutes=time_minutes,
        within_cap=within_cap,
        model=model,
    )

    return result


def check_cap(estimate_result: EstimateResult) -> None:
    """Raise if estimate exceeds the configured spend cap. Call before starting scan."""
    if not estimate_result.within_cap:
        raise ValueError(
            f"Estimated cost ${estimate_result.cost_usd_estimated:.4f} exceeds "
            f"scan cap ${estimate_result.cap_usd:.2f}. "
            f"Lower the scan tier or raise SCAN_SPEND_CAP_USD in .env"
        )


def log_actuals(
    scan_id: int,
    estimated: EstimateResult,
    tokens_actual: int,
    cost_usd_actual: float,
) -> None:
    """Log estimated vs actual for calibration. Call after scan completes."""
    variance_tokens = tokens_actual - estimated.tokens_estimated
    variance_pct = round((variance_tokens / max(estimated.tokens_estimated, 1)) * 100, 1)

    logger.info(
        "scan_actuals",
        scan_id=scan_id,
        tokens_estimated=estimated.tokens_estimated,
        tokens_actual=tokens_actual,
        variance_tokens=variance_tokens,
        variance_pct=variance_pct,
        cost_usd_estimated=estimated.cost_usd_estimated,
        cost_usd_actual=cost_usd_actual,
    )
