CAPTCHA_SIGNATURES = ["hcaptcha", "recaptcha", "cf-challenge", "cloudflare", "just a moment"]


def is_blocked(status_code: int, body: str) -> dict:
    if status_code in (403, 429):
        return {"blocked": True, "reason": f"HTTP {status_code}"}

    if len(body) < 500:
        return {"blocked": True, "reason": "Response too short — likely block page"}

    body_lower = body.lower()
    for sig in CAPTCHA_SIGNATURES:
        if sig in body_lower:
            return {"blocked": True, "reason": f"CAPTCHA detected: {sig}"}

    return {"blocked": False}
