from __future__ import annotations

from fastapi import FastAPI

from cls_congress.api.router import router


def create_app(api_prefix: str = "/api/v1") -> FastAPI:
    app = FastAPI(
        title="Congress Brief API",
        description="Federal legislative intelligence API built from the SPEC-1 congress domain module.",
        version="0.1.0",
    )
    app.include_router(router, prefix=api_prefix)
    return app


app = create_app()

