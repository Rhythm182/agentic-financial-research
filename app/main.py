"""
FastAPI application entrypoint.

Run it locally with:
    uvicorn app.main:app --reload

`uvicorn` is the ASGI server that actually listens on a port and speaks
HTTP; `app.main:app` tells it "import the `app` object from app/main.py".
`--reload` watches files and restarts the server on save, which is what
you want during development (never use it in production).
"""

from fastapi import FastAPI

from app.api import metrics, research
from app.core.config import get_settings
from app.web import routes as web_routes

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    description="Multi-agent investment research platform.",
    version="0.1.0",
)

app.include_router(research.router)
app.include_router(metrics.router)
app.include_router(web_routes.router)


@app.get("/health")
def health_check() -> dict:
    """
    Basic liveness check. Later, Docker/orchestration tooling (and you,
    during demos) can hit this to confirm the API process is up before
    anything talks to the database or Anthropic.
    """
    return {
        "status": "ok",
        "app": settings.app_name,
        "environment": settings.environment,
    }
