"""
mcp_hub/registry/service.py
────────────────────────────
Business logic for the MCP server registry:
  - Register / update / delete servers
  - Search + filtering with pagination
  - Trust score computation
  - Sync tools from a live MCP server
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from mcp_hub.models.server import MCPServer, ServerStatus, ServerTag
from mcp_hub.models.tool import Tool
from mcp_hub.models.user import User
from mcp_hub.schemas.server import ServerCreate, ServerSearchParams, ServerUpdate


class RegistryService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── Create ────────────────────────────────────────────────────────────────

    async def register_server(
        self, payload: ServerCreate, owner: User
    ) -> MCPServer:
        """Register a new MCP server."""
        # Check slug uniqueness
        existing = await self.db.execute(
            select(MCPServer).where(MCPServer.slug == payload.slug)
        )
        if existing.scalar_one_or_none():
            from fastapi import HTTPException
            raise HTTPException(status_code=409, detail=f"Slug '{payload.slug}' already taken")

        server = MCPServer(
            slug=payload.slug,
            name=payload.name,
            description=payload.description,
            long_description=payload.long_description,
            transport=payload.transport,
            endpoint_url=payload.endpoint_url,
            command=payload.command,
            command_args=json.dumps(payload.command_args) if payload.command_args else None,
            version=payload.version,
            author=payload.author,
            author_url=payload.author_url,
            homepage_url=payload.homepage_url,
            repository_url=payload.repository_url,
            icon_url=payload.icon_url,
            license=payload.license,
            category=payload.category,
            owner_id=owner.id,
            status=ServerStatus.PENDING,
        )
        self.db.add(server)
        await self.db.flush()  # get server.id

        # Tags
        for tag in set(payload.tags):
            self.db.add(ServerTag(server_id=server.id, tag=tag))

        await self.db.flush()
        # Re-fetch with eager-loaded relationships for response serialization
        result = await self.db.execute(
            select(MCPServer)
            .where(MCPServer.id == server.id)
            .options(
                selectinload(MCPServer.tags),
                selectinload(MCPServer.tools),
            )
        )
        return result.scalar_one()

    # ── Read ──────────────────────────────────────────────────────────────────

    async def get_server_by_slug(self, slug: str) -> MCPServer | None:
        result = await self.db.execute(
            select(MCPServer)
            .where(MCPServer.slug == slug)
            .options(
                selectinload(MCPServer.tags),
                selectinload(MCPServer.tools),
            )
        )
        return result.scalar_one_or_none()

    async def get_server_by_id(self, server_id: int) -> MCPServer | None:
        result = await self.db.execute(
            select(MCPServer)
            .where(MCPServer.id == server_id)
            .options(
                selectinload(MCPServer.tags),
                selectinload(MCPServer.tools),
            )
        )
        return result.scalar_one_or_none()

    async def search_servers(
        self, params: ServerSearchParams
    ) -> tuple[list[MCPServer], int]:
        """Full-text search + filters. Returns (items, total_count)."""
        query = (
            select(MCPServer)
            .options(selectinload(MCPServer.tags), selectinload(MCPServer.tools))
        )

        # Status filter (default: exclude banned)
        if params.status:
            query = query.where(MCPServer.status == params.status)
        else:
            query = query.where(MCPServer.status != ServerStatus.BANNED)

        # Keyword search across name, description, author
        if params.q:
            term = f"%{params.q.lower()}%"
            query = query.where(
                or_(
                    func.lower(MCPServer.name).like(term),
                    func.lower(MCPServer.description).like(term),
                    func.lower(MCPServer.author).like(term),
                    func.lower(MCPServer.category).like(term),
                )
            )

        if params.category:
            query = query.where(
                func.lower(MCPServer.category) == params.category.lower()
            )

        if params.transport:
            query = query.where(MCPServer.transport == params.transport)

        if params.is_official is not None:
            query = query.where(MCPServer.is_official == params.is_official)

        if params.is_featured is not None:
            query = query.where(MCPServer.is_featured == params.is_featured)

        # Tag filter (server must have ALL requested tags)
        if params.tags:
            for tag in params.tags:
                tag_subq = (
                    select(ServerTag.server_id)
                    .where(func.lower(ServerTag.tag) == tag.lower())
                    .scalar_subquery()
                )
                query = query.where(MCPServer.id.in_(tag_subq))

        # Count total (before pagination)
        count_query = select(func.count()).select_from(query.subquery())
        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        # Sorting
        sort_col_map = {
            "trust_score": MCPServer.trust_score,
            "install_count": MCPServer.install_count,
            "created_at": MCPServer.created_at,
            "call_count": MCPServer.call_count,
            "name": MCPServer.name,
        }
        sort_col = sort_col_map.get(params.sort_by, MCPServer.trust_score)
        if params.sort_dir == "asc":
            query = query.order_by(sort_col.asc())
        else:
            query = query.order_by(sort_col.desc())

        # Pagination
        offset = (params.page - 1) * params.page_size
        query = query.offset(offset).limit(params.page_size)

        result = await self.db.execute(query)
        items = list(result.scalars().unique().all())
        return items, total

    # ── Update ────────────────────────────────────────────────────────────────

    async def update_server(
        self, server: MCPServer, payload: ServerUpdate, requester: User
    ) -> MCPServer:
        from mcp_hub.models.user import UserRole
        from fastapi import HTTPException

        # Only owner or admin may update
        if server.owner_id != requester.id and requester.role != UserRole.ADMIN:
            raise HTTPException(status_code=403, detail="Not the server owner")

        update_data = payload.model_dump(exclude_unset=True)
        tags = update_data.pop("tags", None)
        command_args = update_data.pop("command_args", None)

        for field, value in update_data.items():
            setattr(server, field, value)

        if command_args is not None:
            server.command_args = json.dumps(command_args)

        if tags is not None:
            # Replace tags — delete existing then re-insert
            from sqlalchemy import delete as sa_delete
            await self.db.execute(
                sa_delete(ServerTag).where(ServerTag.server_id == server.id)
            )
            for tag in set(tags):
                self.db.add(ServerTag(server_id=server.id, tag=tag.lower()))

        server.updated_at = datetime.now(timezone.utc)
        await self.db.flush()
        # Re-fetch with eager-loaded relationships for response serialization
        result = await self.db.execute(
            select(MCPServer)
            .where(MCPServer.id == server.id)
            .options(
                selectinload(MCPServer.tags),
                selectinload(MCPServer.tools),
            )
        )
        return result.scalar_one()

    # ── Delete ────────────────────────────────────────────────────────────────

    async def delete_server(self, server: MCPServer, requester: User) -> None:
        from mcp_hub.models.user import UserRole
        from fastapi import HTTPException

        if server.owner_id != requester.id and requester.role != UserRole.ADMIN:
            raise HTTPException(status_code=403, detail="Not the server owner")
        await self.db.delete(server)
        await self.db.flush()

    # ── Tools sync ────────────────────────────────────────────────────────────

    async def upsert_tools(
        self, server_id: int, tools_data: list[dict]
    ) -> list[Tool]:
        """
        Upsert tools discovered from a live MCP server's tools/list call.
        tools_data: list of MCP ToolInfo dicts with 'name', 'description', 'inputSchema'.
        """
        result = await self.db.execute(
            select(Tool).where(Tool.server_id == server_id)
        )
        existing = {t.name: t for t in result.scalars().all()}
        upserted: list[Tool] = []

        for td in tools_data:
            name = td.get("name", "")
            if not name:
                continue
            if name in existing:
                tool = existing[name]
                tool.description = td.get("description")
                tool.input_schema = json.dumps(td.get("inputSchema") or {})
            else:
                tool = Tool(
                    server_id=server_id,
                    name=name,
                    description=td.get("description"),
                    input_schema=json.dumps(td.get("inputSchema") or {}),
                )
                self.db.add(tool)
            upserted.append(tool)

        await self.db.flush()
        return upserted

    # ── Trust score ───────────────────────────────────────────────────────────

    async def recompute_trust_score(self, server: MCPServer) -> float:
        """
        Simple weighted trust score (0–100):
          - Has repo URL: +15
          - Is official: +25
          - Average rating × 8 (max 40)
          - Health = ACTIVE: +10
          - Install count log scale: up to +10
        """
        score = 0.0
        if server.repository_url:
            score += 15
        if server.is_official:
            score += 25
        if server.status == ServerStatus.ACTIVE:
            score += 10

        # Average rating
        from mcp_hub.models.server import ServerRating
        rating_result = await self.db.execute(
            select(func.avg(ServerRating.score)).where(
                ServerRating.server_id == server.id
            )
        )
        avg_rating = rating_result.scalar_one_or_none()
        if avg_rating:
            score += float(avg_rating) * 8

        # Install count (log scale)
        if server.install_count > 0:
            score += min(10, math.log10(server.install_count + 1) * 5)

        server.trust_score = round(min(100.0, score), 2)
        await self.db.flush()
        return server.trust_score
