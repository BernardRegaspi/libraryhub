import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    academic_router,
    attendance_router,
    auth_router,
    catalog_router,
    circulation_router,
    dashboard_router,
    health_router,
    import_export_router,
    inventory_router,
    labels_router,
    patrons_router,
    staff_router,
)
from app.api.routes.attendance_analytics import router as attendance_analytics_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import get_session_factory
from app.services.attendance_close import close_due_visits
from app.services.auth import SESSION_MAX_AGE_SECONDS

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    stop = asyncio.Event()

    async def _loop() -> None:
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=60)
                break
            except TimeoutError:
                db = get_session_factory()()
                try:
                    close_due_visits(db)
                except Exception:
                    logger.exception("attendance closer failed")
                finally:
                    db.close()

    task = asyncio.create_task(_loop())
    try:
        yield
    finally:
        stop.set()
        await task


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    def _response_already_sets_cookie(response, name: str) -> bool:
        prefix = f"{name}="
        return any(
            value.startswith(prefix)
            for value in response.headers.getlist("set-cookie")
        )

    @app.middleware("http")
    async def renew_libraryhub_session(request: Request, call_next):
        response = await call_next(request)
        if not getattr(request.state, "renew_libraryhub_session", False):
            return response
        secure = get_settings().environment != "development"
        base = {
            "max_age": SESSION_MAX_AGE_SECONDS,
            "path": "/",
            "samesite": "lax",
            "secure": secure,
        }
        token = request.cookies.get("libraryhub_session")
        csrf = request.cookies.get("libraryhub_csrf")
        if token and not _response_already_sets_cookie(response, "libraryhub_session"):
            response.set_cookie("libraryhub_session", token, httponly=True, **base)
        if csrf and not _response_already_sets_cookie(response, "libraryhub_csrf"):
            response.set_cookie("libraryhub_csrf", csrf, httponly=False, **base)
        return response

    app.include_router(health_router, prefix=settings.api_v1_prefix)
    app.include_router(auth_router, prefix=settings.api_v1_prefix)
    app.include_router(catalog_router, prefix=settings.api_v1_prefix)
    app.include_router(labels_router, prefix=settings.api_v1_prefix)
    app.include_router(patrons_router, prefix=settings.api_v1_prefix)
    app.include_router(academic_router, prefix=settings.api_v1_prefix)
    app.include_router(circulation_router, prefix=settings.api_v1_prefix)
    app.include_router(dashboard_router, prefix=settings.api_v1_prefix)
    app.include_router(attendance_router, prefix=settings.api_v1_prefix)
    app.include_router(attendance_analytics_router, prefix=settings.api_v1_prefix)
    app.include_router(inventory_router, prefix=settings.api_v1_prefix)
    app.include_router(staff_router, prefix=settings.api_v1_prefix)
    app.include_router(import_export_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()