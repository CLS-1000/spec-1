from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from cls_congress.api.router import router
from spec1_api.auth import ApiKeyMiddleware, check_bind_auth


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Refuse an open off-loopback bind, exactly as spec1_api's lifespan does.

    Covers `uvicorn cls_congress.api.main:app` as long as SPEC1_API_HOST names
    the host; uvicorn's own --host is not visible to the app.
    """
    check_bind_auth(os.environ.get("SPEC1_API_HOST", "127.0.0.1").strip() or "127.0.0.1")
    yield


def create_app(api_prefix: str = "/api/v1") -> FastAPI:
    app = FastAPI(
        title="Congress Brief API",
        description="Federal legislative intelligence API built from the SPEC-1 congress domain module.",
        version="0.1.0",
        lifespan=lifespan,
    )
    # Same key check as spec1_api: with SPEC1_API_KEY set, every route needs it.
    app.add_middleware(ApiKeyMiddleware)
    app.include_router(router, prefix=api_prefix)
    return app


app = create_app()
