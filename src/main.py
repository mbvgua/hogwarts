"""
main entrypoint of the fastapi application. essential work done here includes:
    - registering the applications lifespan
    - define the templates directory
    - define the static directory
    - register the routes used within the application
    - ensure essential error handling within app
    - define route to check applications health

NOTE on what changed: previously the tables were created at import time with a
module level "Base.metadata.create_all()", which meant merely importing this
file touched the database. Schema creation now happens in the lifespan handler,
so it runs once when the server starts and not when a test merely imports the app.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from src.config import get_settings
from src.database.config import Base, engine
from src.database import models  # noqa: F401  (registers the tables on Base)

# Register MVC Controllers (Routers)
from src.controllers import (
    animal_controller,
    auth_controller,
    dashboard_controller,
    financial_controller,
    user_controller,
)
from src.templating import FLASH_SESSION_KEY, templates
from src.deps import resolve_session_user

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """
    application startup/shutdown.

    tables are created here rather than at import time. create_all is additive
    only - it will not alter an existing table, so a schema change needs either
    a fresh database or a migration tool.
    """

    settings.media_dir.mkdir(parents=True, exist_ok=True)

    Base.metadata.create_all(bind=engine)

    yield

    engine.dispose()


app = FastAPI(
    title="Hogwarts",
    description="Farm management system - MVP for animal tracking and financials",
    version="0.2.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
)

# NOTE on ordering: starlette treats the LAST registered middleware as the
# OUTERMOST layer, so the flash middleware must be registered *before*
# SessionMiddleware - otherwise it runs first, request.session is not yet
# populated, and every request raises
# "SessionMiddleware must be installed to access request.session".


@app.middleware("http")
async def flash_middleware(request: Request, call_next):
    """
    lift one-shot flash messages out of the session and expose them on
    "request.state", so templates can render them without every controller
    having to pass them through explicitly.
    """

    flashes = request.session.pop(FLASH_SESSION_KEY, [])
    if not isinstance(flashes, list):
        flashes = []
    request.state.flashes = flashes

    return await call_next(request)


# sessions back the login flow. the cookie is signed with SECRET_KEY, so the
# user id it carries cannot be forged by the client.
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie=settings.session_cookie_name,
    max_age=settings.session_max_age,
    same_site="lax",
    https_only=False,  # set True behind TLS in production
)


# file serving. directories are created eagerly so the mounts never 500 on a
# fresh checkout where static/ or media/ may not have been committed.
Path(settings.static_dir).mkdir(parents=True, exist_ok=True)
Path(settings.media_dir).mkdir(parents=True, exist_ok=True)

app.mount(
    "/static",
    StaticFiles(directory=str(settings.static_dir)),
    name="static",
)
app.mount(
    "/media",
    StaticFiles(directory=str(settings.media_dir)),
    name="media",
)


app.include_router(dashboard_controller.router)
app.include_router(animal_controller.router)
app.include_router(financial_controller.router)
app.include_router(auth_controller.router)
app.include_router(user_controller.router)


@app.get("/health", tags=["System"])
def health():
    """liveness probe - deliberately does not touch the database."""

    return {"status": "ok", "version": app.version}


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def _error_context(request: Request) -> dict:
    """
    shared context for the error pages.

    the current user is resolved separately here because these handlers run
    outside the normal dependency graph - without it the navigation bar would
    render as though a signed-in visitor were anonymous.
    """

    return {"current_user": resolve_session_user(request)}


@app.exception_handler(403)
async def forbidden_handler(request: Request, _exc):
    """RBAC denial. "require_user" raises a 303 to the login page instead."""

    if _wants_json(request):
        return JSONResponse({"detail": "Forbidden"}, status_code=403)

    return templates.TemplateResponse(
        request,
        "errors/403.html",
        {
            **_error_context(request),
            "detail": "You do not have permission to view this page.",
        },
        status_code=403,
    )


@app.exception_handler(404)
async def not_found_handler(request: Request, _exc):
    if _wants_json(request):
        return JSONResponse({"detail": "Not found"}, status_code=404)

    return templates.TemplateResponse(
        request,
        "errors/404.html",
        {
            **_error_context(request),
            "detail": "That page does not exist.",
        },
        status_code=404,
    )


@app.exception_handler(500)
async def server_error_handler(request: Request, _exc: Exception):
    if _wants_json(request):
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    return templates.TemplateResponse(
        request,
        "errors/500.html",
        {
            **_error_context(request),
            "detail": "Something went wrong on our side. Please try again.",
        },
        status_code=500,
    )
