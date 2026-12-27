# @domain:   machine
# @module:   main
# @loc:      gh_main
# @status:   stable
# @depends:  spec1_core, cls_db

from __future__ import annotations


"""spec1_api — FastAPI application factory."""


import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from spec1_core.intelligence.store import resolve_store_path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from spec1_api import __version__
from spec1_api import metrics as _metrics
from spec1_api.auth import ApiKeyMiddleware, BindAuthError, check_bind_auth
from spec1_api.routers import (
    adapters,
    brief,
    calibration,
    congress_brief,
    cycle,
    engine,
    fara,
    health,
    intel,
    leads,
    leg_jud,
    metrics,
    psyop,
    publication,
    legislative_desk,
    narrative_desk,
    runs,
    signals,
    verdicts,
    workspace,
)
from spec1_api.scheduler import maybe_run_on_start, start_scheduler, stop_scheduler

logger = logging.getLogger(__name__)

# In non-production environments, allow common local dev origins including
# "null" (the file:// origin). In production, read from SPEC1_CORS_ORIGINS
# (comma-separated) or default to an empty allowlist.
_DEV_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5500",
    "null",  # file:// origin sent by browsers opening spec1_ui.html directly
]
_STATIC_DIR = Path(__file__).parent / "static"


def _ui_dir() -> Path:
    """Triage Desk directory: ``SPEC1_UI_DIR`` if set, else ``<repo>/ui``."""
    override = os.environ.get("SPEC1_UI_DIR", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[2] / "ui"


def _env_flag(*names: str) -> bool:
    """Return True when any listed env var is set to 'true' (case-insensitive)."""
    for name in names:
        if os.environ.get(name, "").strip().lower() == "true":
            return True
    return False


def _build_cors_origins() -> list[str]:
    env = os.environ.get("SPEC1_ENVIRONMENT", "production")
    if env in ("development", "dev", "local"):
        return _DEV_ORIGINS
    raw = os.environ.get("SPEC1_CORS_ORIGINS", "")
    return [o.strip() for o in raw.split(",") if o.strip()]


def _political_web_enabled() -> bool:
    """Whether to mount the political-web node and ingest APIs.

    Off by default — opt in with SPEC1_POLITICAL_WEB=true.
    Legacy alias SPEC1_POLITICAL_WEB_ENABLED=true is also accepted.
    """
    return _env_flag("SPEC1_POLITICAL_WEB", "SPEC1_POLITICAL_WEB_ENABLED")


def _api_host() -> str:
    return os.environ.get("SPEC1_API_HOST", "127.0.0.1").strip() or "127.0.0.1"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan — refuse an open off-loopback bind, then start/stop scheduler.

    Also covers ``uvicorn spec1_api.main:app`` run directly, as long as
    SPEC1_API_HOST names the host (the Docker image sets it).
    """
    check_bind_auth(_api_host())
    start_scheduler()
    maybe_run_on_start()
    yield
    stop_scheduler()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="SPEC-1 Intelligence API",
        description="Real-time OSINT intelligence engine API",
        version=__version__,
        lifespan=lifespan,
    )

    # Starlette executes middleware in reverse registration order (last-registered
    # runs outermost). Register ApiKey first, then CORS so CORS wraps everything
    # and headers are present even on 403 responses from ApiKeyMiddleware.
    cors_origins = _build_cors_origins()
    app.add_middleware(ApiKeyMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=bool(cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )
    ui_dir = _ui_dir()

    @app.get("/", include_in_schema=False)
    async def ui_root() -> FileResponse:
        """Serve the Triage Desk (``ui/index.html``); the console if it is absent."""
        path = ui_dir / "index.html"
        if not path.is_file():
            path = _STATIC_DIR / "index.html"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="UI not found")
        return FileResponse(path, media_type="text/html")

    @app.get("/console/", include_in_schema=False)
    async def console_ui() -> FileResponse:
        """Serve the original SPEC-1 console UI (previously at ``/``)."""
        path = _STATIC_DIR / "index.html"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Console UI not found")
        return FileResponse(path, media_type="text/html")

    @app.get("/spec1_political_web.html", include_in_schema=False)
    async def political_intel_viewer() -> FileResponse:
        """Serve the standalone political intelligence viewer."""
        path = _STATIC_DIR / "spec1_political_web.html"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Political intel viewer not found")
        return FileResponse(path, media_type="text/html")

    @app.get("/spec1_intelligence_export.json", include_in_schema=False)
    async def political_intel_data() -> FileResponse:
        """Serve the intelligence export JSON for the political intel viewer."""
        store = str(resolve_store_path())
        path = Path(store).parent / "spec1_intelligence_export.json"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Intelligence export not found")
        return FileResponse(path, media_type="application/json")

    # ── Request-latency middleware ─────────────────────────────────────────────
    @app.middleware("http")
    async def _metrics_middleware(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        duration = time.perf_counter() - start
        _metrics.record_request(
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration=duration,
        )
        return response

    _V1 = "/api/v1"
    app.include_router(health.router)        # GET /health  (no prefix — public)
    app.include_router(health.router, prefix=_V1)  # GET /api/v1/health (legacy path — public)
    app.include_router(metrics.router)       # GET /metrics (no prefix — public)
    app.include_router(signals.router, prefix=_V1)
    app.include_router(intel.router, prefix=_V1)
    app.include_router(leads.router, prefix=_V1)
    app.include_router(brief.router, prefix=_V1)
    app.include_router(psyop.router, prefix=_V1)
    app.include_router(fara.router, prefix=_V1)
    app.include_router(cycle.router, prefix=_V1)
    app.include_router(verdicts.router, prefix=_V1)
    app.include_router(calibration.router, prefix=_V1)
    app.include_router(publication.router, prefix=_V1)
    app.include_router(workspace.router, prefix=_V1)
    app.include_router(leg_jud.router, prefix=_V1)
    app.include_router(adapters.router, prefix=_V1)
    app.include_router(congress_brief.router, prefix=_V1)
    app.include_router(runs.router, prefix=_V1)
    app.include_router(legislative_desk.router, prefix=_V1)
    app.include_router(narrative_desk.router, prefix=_V1)
    app.include_router(engine.router, prefix=_V1)   # /intelligence/latest, /kill (from spec1_core.api)

    @app.get("/desk/legislative", include_in_schema=False)
    @app.get("/desk/legislative/", include_in_schema=False)
    async def legislative_desk_ui() -> FileResponse:
        """Serve the Legislative & Judicial Desk view (``ui/legislative.html``)."""
        path = ui_dir / "legislative.html"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Legislative desk UI not found")
        return FileResponse(path, media_type="text/html")

    @app.get("/desk/narrative", include_in_schema=False)
    @app.get("/desk/narrative/", include_in_schema=False)
    async def narrative_ui() -> FileResponse:
        """Serve the Narrative & Publisher Desk (``ui/narrative.html``)."""
        path = ui_dir / "narrative.html"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Narrative desk UI not found")
        return FileResponse(path, media_type="text/html")

    @app.get("/verdicts/", include_in_schema=False)
    async def verdicts_ui() -> FileResponse:
        """Serve the verdict-filing web UI."""
        path = _STATIC_DIR / "verdicts.html"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Verdicts UI not found")
        return FileResponse(path, media_type="text/html")

    # The Portland Political Web viewer (/portland-web) was retired on 2026-11-23:
    # it was hand-coded and uncited. The page is archived, unserved, under
    # _ARCHIVE/political-web/. The flag still gates the node and ingest APIs.
    if _political_web_enabled():
        from spec1_api.routers import ingest, nodes

        app.include_router(nodes.router, prefix="/api/v1")
        app.include_router(ingest.router, prefix="/api/v1")

    # The ui/ directory at "/" — mounted last so every route above wins.
    if ui_dir.is_dir():
        app.mount("/", StaticFiles(directory=ui_dir, html=True), name="ui")

    return app


app = create_app()


def run() -> None:
    """Serve the API on SPEC1_API_HOST:SPEC1_API_PORT (default 127.0.0.1:8000).

    Exits with status 2 before binding when the host is not loopback and
    SPEC1_API_KEY is not set.
    """
    import sys

    import uvicorn

    host = _api_host()
    try:
        check_bind_auth(host)
    except BindAuthError as exc:
        print(f"spec1_api: refusing to start: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    port = int(os.environ.get("SPEC1_API_PORT", "8000"))
    uvicorn.run("spec1_api.main:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    run()
