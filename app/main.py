"""FastAPI application entry point."""
from __future__ import annotations

from fastapi import FastAPI

from .api import router

app = FastAPI(
    title="IP clip boundary validation",
    version="1.0.0",
    description="Snap model-proposed clips to ASR sentence boundaries and enforce 30-60s.",
)
app.include_router(router)


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}
