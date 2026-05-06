AVG_JD_TOKENS = 600          # average tokens per job description
AVG_RESUME_TOKENS = 800      # average tokens per resume parse
TOKENS_PER_SKILL_SCORE = 200 # displacement scoring per unique skill
APPROX_UNIQUE_SKILLS = 40    # estimated unique skills per scan

COST_PER_1K_TOKENS_USD = 0.0002  # OpenRouter gpt-4o-mini approximate


def estimate(tier: int, resume_length_chars: int = 4000) -> dict:
    resume_tokens = max(int(resume_length_chars / 4), AVG_RESUME_TOKENS)
    jd_tokens = tier * AVG_JD_TOKENS
    displacement_tokens = APPROX_UNIQUE_SKILLS * TOKENS_PER_SKILL_SCORE
    total_tokens = resume_tokens + jd_tokens + displacement_tokens
    cost_usd = (total_tokens / 1000) * COST_PER_1K_TOKENS_USD
    minutes = round((tier * 18) / 60, 1)  # ~18 seconds per job

    return {
        "tier": tier,
        "tokens_estimated": total_tokens,
        "cost_usd_estimated": round(cost_usd, 4),
        "time_minutes_estimated": minutes,
    }
