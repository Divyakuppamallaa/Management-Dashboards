import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.staticfiles import StaticFiles

from . import ats_api, auth, automation_api, candidate_api, candidate_directory, cin_api, crm_api, document_api, screening_api
from .config import Settings
from .db import build_engine
from .outbound_mail import candidate_mail_loop


class HireFlowWeb(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            app_routes = ("crm", "ats", "login", "register", "forgot-password", "reset-password", "careers", "candidate")
            segments = Path(path).parts
            if exc.status_code == 404 and segments and segments[0] in app_routes:
                return await super().get_response("index.html", scope)
            raise


def create_app(settings: Settings | None = None):
    settings = settings or Settings.from_env()
    engine = build_engine(settings.database_url) if settings.database_url else None
    expected_revisions = set()
    if engine is not None:
        migration_config = Path(__file__).resolve().parents[1] / "database" / "alembic.ini"
        expected_revisions = set(ScriptDirectory.from_config(Config(str(migration_config))).get_heads())

    @asynccontextmanager
    async def lifespan(_app):
        tasks = []
        if engine is not None and settings.candidate_mail_worker and auth.mail_ready(settings):
            tasks.append(asyncio.create_task(candidate_mail_loop(engine, settings)))
        if engine is not None and settings.automation_worker:
            tasks.append(asyncio.create_task(automation_api.automation_worker_loop(engine)))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError):
                    await task
            if engine is not None:
                engine.dispose()

    app = FastAPI(title="HireFlow API", version="2.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.add_middleware(
        CORSMiddleware, allow_origins=list(settings.origins), allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def guard_origin(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            # Originless API clients can write. Browser writes across origins must identify their origin.
            untrusted = (origin not in settings.origins if origin is not None
                         else request.headers.get("sec-fetch-site") in {"same-site", "cross-site"})
            if untrusted:
                return JSONResponse({"detail": "This origin cannot change HireFlow data"}, status_code=403)
        response = await call_next(request)
        if request.url.path.startswith("/api/") or request.url.path in {"/companies", "/leads"}:
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if settings.production:
            response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]} for error in exc.errors()
        ]})

    @app.get("/health", tags=["Health"])
    def health():
        return {"status": "ok"}

    @app.get("/ready", tags=["Health"])
    @app.get("/db-health", tags=["Health"], deprecated=True)
    def readiness():
        if engine is not None:
            try:
                with engine.connect() as db:
                    revisions = set(db.execute(text("SELECT version_num FROM hf_schema_version")).scalars())
                if revisions == expected_revisions:
                    return {"status": "ready", "database": "connected"}
            except SQLAlchemyError:
                pass
        return JSONResponse({"status": "unavailable"}, status_code=503)

    for router in (auth.router, auth.admin_router, automation_api.router, crm_api.router, cin_api.router, crm_api.legacy,
                   ats_api.router, candidate_directory.router, candidate_api.router, document_api.router, screening_api.router):
        app.include_router(router)
    if settings.web_root:
        if not (settings.web_root / "index.html").is_file():
            raise ValueError("HIREFLOW_WEB_ROOT must point to the Vite build directory")
        app.mount("/", HireFlowWeb(directory=settings.web_root, html=True), name="frontend")
    return app


app = create_app()
