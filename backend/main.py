"""API factory. Database migrations and catalog imports run separately."""

import json
import logging
import os
import secrets
import time
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from . import (
    archive_page,
    auth,
    community,
    destinations,
    discovery,
    library,
    live,
    media,
    monitor,
    planning,
    recommend,
    releases,
    services,
    watch,
)
from .db import Movie, database_url, make_engine

log = logging.getLogger("matinee")
logging.basicConfig(level=logging.INFO, format="%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


def create_app(url: str | None = None, secret: str | None = None) -> FastAPI:
    load_dotenv()
    app = FastAPI(title="Vishal Rangmanch", version="3.0")
    secret = secret or os.getenv("JWT_SECRET")
    server_sessions = bool(os.getenv("VERCEL") and database_url().startswith("postgres") and not secret)
    if not server_sessions and not secret and os.getenv("APP_ENV") != "production":
        secret = secrets.token_urlsafe(48)
    if not server_sessions and (not secret or len(secret) < 32):
        raise RuntimeError("Configure JWT_SECRET with at least 32 random characters")
    app.state.secret = secret
    app.state.engine = make_engine(url or database_url())
    origins = os.getenv("CORS_ORIGINS", "").split(",")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[s.strip() for s in origins if s.strip() and s.strip() != "*"],
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    counts = defaultdict(int)
    window = 0

    @app.middleware("http")
    async def observe(request: Request, call_next):
        nonlocal window
        start = time.monotonic()
        rid = uuid4().hex
        if int(start // 60) != window:
            counts.clear()
            window = int(start // 60)
        path = request.url.path
        restricted = path.rstrip("/") in {
            "/api/v1/auth/register",
            "/api/v1/auth/login",
            "/api/v1/browser/login",
            "/api/v1/assistant",
            "/api/v1/assistant/free",
            "/api/v1/google/callback",
        }
        key = (request.client.host if request.client else "local", restricted)
        counts[key] += 1
        try:
            if counts[key] > (30 if restricted else 600) and path not in ("/health", "/ready", "/metrics"):
                response = JSONResponse(
                    {"detail": "Try again in a minute"}, 429, headers={"Retry-After": "60"}
                )
            else:
                response = await call_next(request)
        except Exception as exc:
            log.error(json.dumps(dict(request_id=rid, error=type(exc).__name__)))
            response = JSONResponse({"detail": "Internal service error"}, 500)
        response.headers["X-Request-ID"] = rid
        route = getattr(request.scope.get("route"), "path", "unknown")
        elapsed = time.monotonic() - start
        monitor.requests.labels(route, str(response.status_code)).inc()
        monitor.latency.labels(route).observe(elapsed)
        if request.method == "GET" and response.status_code == 200 and path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=86400, s-maxage=604800"
        elif request.method == "GET" and response.status_code == 200 and path == "/api/v1/features":
            response.headers["Cache-Control"] = "public, max-age=60, s-maxage=300, stale-while-revalidate=60"
        elif (
            request.method == "GET"
            and response.status_code == 200
            and path.startswith(("/api/v1/discover/", "/api/v1/trailer/", "/api/v1/explore/film/"))
        ):
            response.headers["Cache-Control"] = "private, max-age=600"
            if path.startswith("/api/v1/discover/"):
                response.headers["Vercel-CDN-Cache-Control"] = (
                    "public, s-maxage=600, stale-while-revalidate=3600"
                )
        elif (
            path.startswith(("/api/v1/watch/", "/api/v1/destinations/"))
            and request.method == "GET"
            and response.status_code == 200
        ):
            response.headers["Cache-Control"] = (
                "public, max-age=300, s-maxage=900, stale-while-revalidate=300"
            )
        elif path.startswith("/api/v1/"):
            response.headers["Cache-Control"] = "no-store"
        elif path == "/" and response.status_code == 200 and request.method == "GET":
            # Search input is reflected in the page. Only share the fixed homepage and public film links.
            params = request.query_params
            public = not params or (list(params) == ["similar"] and len(params.getlist("similar")) == 1)
            response.headers["Cache-Control"] = (
                "public, max-age=300, s-maxage=86400, stale-while-revalidate=3600"
                if public
                else "private, max-age=60"
            )
        log.info(
            json.dumps(
                dict(
                    request_id=rid,
                    route=route,
                    method=request.method,
                    status=response.status_code,
                    duration_ms=round(elapsed * 1000, 2),
                )
            )
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse(
            {"detail": "Invalid request", "fields": [str(e["loc"][-1]) for e in exc.errors() if e["loc"]]},
            422,
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_failure(request, exc):
        return JSONResponse({"detail": "Database unavailable"}, 503)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        with app.state.engine.connect() as conn:
            if not conn.scalar(select(Movie.id).limit(1)):
                raise HTTPException(503, "Movie catalog is empty")
        return {"status": "ready"}

    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(library.router, prefix="/api/v1")
    app.include_router(live.router)
    app.include_router(recommend.router)
    app.include_router(monitor.router)
    app.include_router(planning.router)
    app.include_router(archive_page.router)
    app.include_router(discovery.router)
    app.include_router(community.router)
    app.include_router(services.router)
    app.include_router(destinations.router)
    app.include_router(releases.router)
    app.include_router(watch.router)

    @app.get("/sw.js", include_in_schema=False)
    def worker():
        return FileResponse(Path(__file__).with_name("sw.js"), media_type="application/javascript")

    app.mount("/assets", StaticFiles(directory=Path(__file__).with_name("assets")), name="web-assets")
    app.include_router(media.router, prefix="/api/v1")
    return app
