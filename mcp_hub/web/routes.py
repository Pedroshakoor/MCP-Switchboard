"""
mcp_hub/web/routes.py
──────────────────────
HTMX-powered web dashboard routes.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.database import get_db
from mcp_hub.models.server import MCPServer, ServerStatus
from mcp_hub.models.tool import Tool
from mcp_hub.models.user import User
from mcp_hub.registry.service import RegistryService
from mcp_hub.schemas.server import ServerSearchParams
from mcp_hub.security.auth import get_current_user_optional

templates = Jinja2Templates(directory="templates")
router = APIRouter(tags=["Web Dashboard"])


@router.get("/", response_class=HTMLResponse)
async def index(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    # Stats for hero section
    total_servers = (await db.execute(
        select(func.count(MCPServer.id))
        .where(MCPServer.status == ServerStatus.ACTIVE)
    )).scalar_one()

    total_tools = (await db.execute(
        select(func.count(Tool.id))
    )).scalar_one()

    # Featured servers
    result = await db.execute(
        select(MCPServer)
        .where(MCPServer.is_featured == True, MCPServer.status == ServerStatus.ACTIVE)
        .options(selectinload(MCPServer.tags), selectinload(MCPServer.tools))
        .order_by(MCPServer.trust_score.desc())
        .limit(6)
    )
    featured = list(result.scalars().unique().all())

    # Recent servers
    result = await db.execute(
        select(MCPServer)
        .where(MCPServer.status == ServerStatus.ACTIVE)
        .options(selectinload(MCPServer.tags), selectinload(MCPServer.tools))
        .order_by(MCPServer.created_at.desc())
        .limit(6)
    )
    recent = list(result.scalars().unique().all())

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "current_user": current_user,
            "total_servers": total_servers,
            "total_tools": total_tools,
            "featured": featured,
            "recent": recent,
        },
    )


@router.get("/servers", response_class=HTMLResponse)
async def servers_page(
    request: Request,
    q: str | None = None,
    category: str | None = None,
    page: int = 1,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    params = ServerSearchParams(q=q, category=category, page=page, page_size=24)
    svc = RegistryService(db)
    items, total = await svc.search_servers(params)
    pages = max(1, -(-total // 24))

    # Get unique categories for sidebar filter
    cat_result = await db.execute(
        select(MCPServer.category, func.count(MCPServer.id).label("cnt"))
        .where(MCPServer.status != ServerStatus.BANNED, MCPServer.category.is_not(None))
        .group_by(MCPServer.category)
        .order_by(func.count(MCPServer.id).desc())
    )
    categories = [(row.category, row.cnt) for row in cat_result]

    # HTMX partial vs full page
    template_name = "partials/server_list.html" if request.headers.get("HX-Request") else "servers.html"

    return templates.TemplateResponse(
        template_name,
        {
            "request": request,
            "current_user": current_user,
            "servers": items,
            "total": total,
            "page": page,
            "pages": pages,
            "q": q or "",
            "category": category or "",
            "categories": categories,
        },
    )


@router.get("/servers/{slug}", response_class=HTMLResponse)
async def server_detail(
    slug: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    from fastapi import HTTPException
    svc = RegistryService(db)
    server = await svc.get_server_by_slug(slug)
    if not server:
        raise HTTPException(status_code=404, detail="Server not found")

    return templates.TemplateResponse(
        "server_detail.html",
        {
            "request": request,
            "current_user": current_user,
            "server": server,
        },
    )


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    if not current_user:
        from fastapi.responses import RedirectResponse
        return RedirectResponse("/login")

    # User's own servers
    result = await db.execute(
        select(MCPServer)
        .where(MCPServer.owner_id == current_user.id)
        .options(selectinload(MCPServer.tags), selectinload(MCPServer.tools))
        .order_by(MCPServer.created_at.desc())
    )
    my_servers = list(result.scalars().unique().all())

    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "current_user": current_user,
            "my_servers": my_servers,
        },
    )
