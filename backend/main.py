from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from contextlib import asynccontextmanager
from pathlib import Path

from config import settings
from database import engine
from services.logger import get_logger
from api.routes import resume, scan, results, history, admin
from api.middleware.rate_limiter import RateLimiterMiddleware

FRONTEND_DIST = Path(__file__).parent.parent / "frontend" / "dist"

# Import all models so Alembic/metadata can see them
import models  # noqa: F401

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("startup", service="job-intelligence-agent", env=settings.APP_ENV)
    # Mark any scans that were left in_progress from a previous crashed session
    await _cleanup_stale_scans()
    yield
    await engine.dispose()
    logger.info("shutdown", service="job-intelligence-agent")


async def _cleanup_stale_scans():
    """Any scan still in_progress at startup was orphaned by a crash — mark failed."""
    from sqlalchemy import text
    from database import AsyncSessionLocal
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            text("UPDATE scans SET status='failed', error_message='Server restarted mid-scan' "
                 "WHERE status IN ('in_progress', 'started')")
        )
        if result.rowcount:
            logger.warning("stale_scans_reset", count=result.rowcount)
        await db.commit()


app = FastAPI(
    title="Job Intelligence Agent",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(RateLimiterMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[f"http://localhost:{settings.FRONTEND_PORT}"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(resume.router, prefix="/api/resume", tags=["resume"])
app.include_router(scan.router, prefix="/api/scan", tags=["scan"])
app.include_router(results.router, prefix="/api/results", tags=["results"])
app.include_router(history.router, prefix="/api/history", tags=["history"])
app.include_router(admin.router, prefix="/api/admin", tags=["admin"])


@app.get("/health")
async def health():
    return {"status": "ok"}


# Serve React frontend — must be last so API routes take priority
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        return FileResponse(FRONTEND_DIST / "index.html")
