def forge(user_agent: str, locale: str = "en-US") -> dict:
    """Build a complete, consistent header set matching the claimed browser fingerprint."""
    is_chrome = "Chrome" in user_agent
    return {
        "User-Agent": user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": f"{locale},{locale.split('-')[0]};q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Cache-Control": "max-age=0",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
        **({"Sec-CH-UA": '"Chromium";v="124", "Google Chrome";v="124"',
            "Sec-CH-UA-Mobile": "?0",
            "Sec-CH-UA-Platform": '"Windows"'} if is_chrome else {}),
    }
