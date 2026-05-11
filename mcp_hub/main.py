"""
mcp_hub/main.py
───────────────
FastAPI application factory with lifespan startup/shutdown.

Startup sequence:
  1. Create DB tables (SQLite dev) or verify Alembic migrations (PostgreSQL)
  2. Bootstrap admin user if BOOTSTRAP_ADMIN_* env vars are set
  3. Start background health monitor
  4. Mount all routers

Shutdown:
  1. Stop health monitor
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from mcp_hub.config import get_settings
from mcp_hub.database import AsyncSessionFactory, create_tables
from mcp_hub.health.monitor import get_monitor

settings = get_settings()
logger = logging.getLogger("mcp_hub")

# ── Rate limiter ──────────────────────────────────────────────────────────────
limiter = Limiter(key_func=get_remote_address, default_limits=[f"{settings.rate_limit_rpm}/minute"])


# ── Lifespan ──────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # ─── Startup ───────────────────────────────────────────────────────────
    logging.basicConfig(
        level=logging.DEBUG if settings.debug else logging.INFO,
        format="%(asctime)s %(levelname)-8s %(name)s  %(message)s",
    )
    logger.info("Starting %s v%s", settings.app_name, settings.app_version)

    # Create tables (SQLite dev) — in prod use Alembic migrations
    if settings.is_sqlite:
        await create_tables()
        logger.info("SQLite tables created/verified")

    # Bootstrap admin user
    await _bootstrap_admin()

    # Start health monitor
    monitor = get_monitor()
    monitor.start()

    yield

    # ─── Shutdown ──────────────────────────────────────────────────────────
    monitor.stop()
    logger.info("%s shut down", settings.app_name)


async def _bootstrap_admin() -> None:
    """Create the first admin user if no users exist."""
    from sqlalchemy import select, func
    from mcp_hub.models.user import User, UserRole
    from mcp_hub.security.auth import hash_password

    async with AsyncSessionFactory() as db:
        count_result = await db.execute(select(func.count(User.id)))
        count = count_result.scalar_one()
        if count == 0:
            admin = User(
                email=settings.bootstrap_admin_email,
                username="admin",
                hashed_password=hash_password(settings.bootstrap_admin_password),
                display_name="Administrator",
                role=UserRole.ADMIN,
                is_active=True,
                is_verified=True,
            )
            db.add(admin)
            await db.commit()
            logger.warning(
                "Bootstrap admin created: %s — CHANGE THE PASSWORD!",
                settings.bootstrap_admin_email,
            )


# ── App factory ───────────────────────────────────────────────────────────────
def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Universal MCP Registry, Smart Router, and Security Layer. "
            "Connect once, access everything."
        ),
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    # ── Rate limiting ─────────────────────────────────────────────────────
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # ── CORS ──────────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if settings.debug else settings.allowed_hosts.split(","),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Static files ──────────────────────────────────────────────────────
    app.mount("/static", StaticFiles(directory="static"), name="static")

    # ── API Routers ───────────────────────────────────────────────────────
    from mcp_hub.registry.router import router as registry_router
    from mcp_hub.registry.auth_router import router as auth_router
    from mcp_hub.proxy.router import router as proxy_router
    from mcp_hub.ai.router import router as ai_router
    from mcp_hub.web.routes import router as web_router

    app.include_router(registry_router)
    app.include_router(auth_router)
    app.include_router(proxy_router)
    app.include_router(ai_router)
    app.include_router(web_router)  # must be last (catches /*)

    # ── Health endpoint ───────────────────────────────────────────────────
    @app.get("/health", tags=["System"], include_in_schema=False)
    async def health():
        return {"status": "ok", "version": settings.app_version}

    return app


# ── Entry point ───────────────────────────────────────────────────────────────
app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "mcp_hub.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
