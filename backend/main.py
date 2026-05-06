from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from config import settings
from database import engine
from services.logger import get_logger
from api.routes import resume, scan, results, history
from api.middleware.rate_limiter import RateLimiterMiddleware

# Import all models so Alembic/metadata can see them
import models  # noqa: F401

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("startup", service="job-intelligence-agent", env=settings.APP_ENV)
    yield
    await engine.dispose()
    logger.info("shutdown", service="job-intelligence-agent")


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


@app.get("/health")
async def health():
    return {"status": "ok"}
