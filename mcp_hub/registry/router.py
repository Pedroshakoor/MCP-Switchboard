"""
mcp_hub/registry/router.py
──────────────────────────
REST API routes for the MCP server registry.

  GET    /api/v1/servers              — list / search
  POST   /api/v1/servers              — register new server
  GET    /api/v1/servers/{slug}       — get details
  PATCH  /api/v1/servers/{slug}       — update
  DELETE /api/v1/servers/{slug}       — delete
  POST   /api/v1/servers/{slug}/rate  — submit rating
  POST   /api/v1/servers/{slug}/sync-tools — sync tools from live server
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.database import get_db
from mcp_hub.models.server import ServerRating
from mcp_hub.models.user import User
from mcp_hub.registry.service import RegistryService
from mcp_hub.schemas.server import (
    ServerCreate,
    ServerList,
    ServerRead,
    ServerSearchParams,
    ServerUpdate,
)
from mcp_hub.security.auth import get_current_user, get_current_user_optional
from mcp_hub.security.audit import log_event
from mcp_hub.models.audit import AuditEventType

router = APIRouter(prefix="/api/v1/servers", tags=["Registry"])


# ── Helper ────────────────────────────────────────────────────────────────────

async def _get_server_or_404(slug: str, db: AsyncSession) -> "MCPServer":  # noqa: F821
    svc = RegistryService(db)
    server = await svc.get_server_by_slug(slug)
    if not server:
        raise HTTPException(status_code=404, detail=f"Server '{slug}' not found")
    return server


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("", response_model=ServerList, summary="List / search MCP servers")
async def list_servers(
    q: str | None = Query(None, description="Keyword search"),
    category: str | None = Query(None),
    tags: list[str] = Query(default=[]),
    transport: str | None = Query(None),
    is_official: bool | None = Query(None),
    is_featured: bool | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    sort_by: str = Query("trust_score"),
    sort_dir: str = Query("desc"),
    db: AsyncSession = Depends(get_db),
):
    params = ServerSearchParams(
        q=q,
        category=category,
        tags=tags,
        transport=transport,
        is_official=is_official,
        is_featured=is_featured,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    svc = RegistryService(db)
    items, total = await svc.search_servers(params)
    pages = max(1, -(-total // page_size))  # ceiling division
    return ServerList(items=items, total=total, page=page, page_size=page_size, pages=pages)


@router.post(
    "",
    response_model=ServerRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new MCP server",
)
async def register_server(
    payload: ServerCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    svc = RegistryService(db)
    server = await svc.register_server(payload, owner=current_user)
    await log_event(
        db,
        event_type=AuditEventType.SERVER_REGISTERED,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        server_id=server.id,
        extra={"slug": server.slug},
    )
    return server


@router.get("/{slug}", response_model=ServerRead, summary="Get server details")
async def get_server(
    slug: str,
    db: AsyncSession = Depends(get_db),
):
    return await _get_server_or_404(slug, db)


@router.patch("/{slug}", response_model=ServerRead, summary="Update server metadata")
async def update_server(
    slug: str,
    payload: ServerUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    server = await _get_server_or_404(slug, db)
    svc = RegistryService(db)
    updated = await svc.update_server(server, payload, requester=current_user)
    await log_event(
        db,
        event_type=AuditEventType.SERVER_UPDATED,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        server_id=server.id,
    )
    return updated


@router.delete(
    "/{slug}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete / unregister a server",
)
async def delete_server(
    slug: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    server = await _get_server_or_404(slug, db)
    svc = RegistryService(db)
    await svc.delete_server(server, requester=current_user)
    await log_event(
        db,
        event_type=AuditEventType.SERVER_DELETED,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        server_id=server.id,
    )


@router.post("/{slug}/rate", response_model=ServerRead, summary="Rate a server (1–5 stars)")
async def rate_server(
    slug: str,
    score: Annotated[int, Query(ge=1, le=5)],
    review: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from sqlalchemy import select
    server = await _get_server_or_404(slug, db)

    # Upsert rating
    result = await db.execute(
        select(ServerRating).where(
            ServerRating.server_id == server.id,
            ServerRating.user_id == current_user.id,
        )
    )
    rating = result.scalar_one_or_none()
    if rating:
        rating.score = score
        rating.review = review
    else:
        db.add(ServerRating(
            server_id=server.id,
            user_id=current_user.id,
            score=score,
            review=review,
        ))

    svc = RegistryService(db)
    await svc.recompute_trust_score(server)
    await db.flush()
    # Re-fetch with eager loading for serialization
    return await svc.get_server_by_slug(slug)


@router.post(
    "/{slug}/sync-tools",
    response_model=ServerRead,
    summary="Pull tool list from the live MCP server and update the registry",
)
async def sync_tools(
    slug: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    server = await _get_server_or_404(slug, db)

    # Only works for SSE/HTTP transports right now
    if not server.endpoint_url:
        raise HTTPException(
            status_code=400,
            detail="Server has no endpoint_url; cannot auto-sync tools",
        )

    from mcp_hub.proxy.mcp_client import MCPClientManager
    try:
        client_mgr = MCPClientManager()
        tools_data = await client_mgr.list_tools(server)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to reach server: {exc}")

    svc = RegistryService(db)
    await svc.upsert_tools(server.id, tools_data)
    await db.refresh(server)
    return server
