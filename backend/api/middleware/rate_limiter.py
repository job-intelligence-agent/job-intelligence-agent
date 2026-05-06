from fastapi import Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
import time

_active_scans = 0
_last_scan_time = 0.0
COOLDOWN_SECONDS = 600  # 10 minutes default


class RateLimiterMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        global _active_scans, _last_scan_time
        if request.url.path == "/api/scan/start" and request.method == "POST":
            if _active_scans >= 1:
                raise HTTPException(status_code=429, detail="A scan is already in progress")
            elapsed = time.time() - _last_scan_time
            if _last_scan_time > 0 and elapsed < COOLDOWN_SECONDS:
                wait = int(COOLDOWN_SECONDS - elapsed)
                raise HTTPException(status_code=429, detail=f"Cooldown active. Wait {wait}s")
        return await call_next(request)
