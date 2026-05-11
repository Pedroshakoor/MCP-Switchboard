"""
mcp_hub/proxy/dispatcher.py
────────────────────────────
Smart tool call dispatcher.

Given a tool name (possibly "server-slug/tool-name" or just "tool-name"),
it:
  1. Resolves which backend server(s) can handle the tool
  2. Checks permissions
  3. Calls the tool, with fallback to secondary servers on failure
  4. Records audit log entry
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from mcp_hub.models.audit import AuditEventType
from mcp_hub.models.server import MCPServer, ServerStatus
from mcp_hub.models.tool import Tool
from mcp_hub.models.user import APIKey, User
from mcp_hub.proxy.mcp_client import MCPCallError, MCPClientManager
from mcp_hub.security.audit import log_event
from mcp_hub.security.permissions import is_tool_allowed


class DispatchResult:
    def __init__(
        self,
        *,
        result: Any,
        server_slug: str,
        tool_name: str,
        latency_ms: int,
    ) -> None:
        self.result = result
        self.server_slug = server_slug
        self.tool_name = tool_name
        self.latency_ms = latency_ms


class ToolDispatcher:
    """
    Dispatches tool calls to the appropriate backend MCP server.
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self._client = MCPClientManager()

    async def dispatch(
        self,
        *,
        tool_ref: str,
        arguments: dict[str, Any],
        user: User,
        api_key: APIKey | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> DispatchResult:
        """
        Resolve and invoke a tool.

        tool_ref formats accepted:
          - "server-slug/tool-name"   → use that specific server
          - "tool-name"               → auto-resolve to best available server

        Raises HTTPException on permission denial or all-server failure.
        """
        from fastapi import HTTPException

        server_slug, tool_name = self._parse_tool_ref(tool_ref)

        # Resolve candidate servers
        candidates = await self._resolve_candidates(server_slug, tool_name)
        if not candidates:
            raise HTTPException(
                status_code=404,
                detail=f"No active server found for tool '{tool_ref}'",
            )

        last_error: Exception | None = None

        for server, tool in candidates:
            # Permission check
            allowed, reason = await is_tool_allowed(
                db=self.db,
                user=user,
                api_key=api_key,
                server_id=server.id,
                tool_name=tool_name,
            )
            if not allowed:
                await log_event(
                    self.db,
                    event_type=AuditEventType.TOOL_CALL_DENIED,
                    user_id=user.id,
                    api_key_id=api_key.id if api_key else None,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    server_id=server.id,
                    tool_name=tool_name,
                    response_status="denied",
                    extra={"reason": reason},
                )
                raise HTTPException(
                    status_code=403,
                    detail=f"Tool '{tool_name}' on '{server.slug}' denied: {reason}",
                )

            # Attempt the call
            t0 = time.monotonic()
            try:
                result = await self._client.call_tool(server, tool_name, arguments)
                latency_ms = int((time.monotonic() - t0) * 1000)

                # Increment call counters
                server.call_count = (server.call_count or 0) + 1
                tool.call_count = (tool.call_count or 0) + 1
                await self.db.flush()

                await log_event(
                    self.db,
                    event_type=AuditEventType.TOOL_CALL,
                    user_id=user.id,
                    api_key_id=api_key.id if api_key else None,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    server_id=server.id,
                    tool_name=tool_name,
                    response_status="ok",
                    latency_ms=latency_ms,
                    extra={"server_slug": server.slug},
                )

                return DispatchResult(
                    result=result,
                    server_slug=server.slug,
                    tool_name=tool_name,
                    latency_ms=latency_ms,
                )

            except MCPCallError as exc:
                last_error = exc
                latency_ms = int((time.monotonic() - t0) * 1000)
                await log_event(
                    self.db,
                    event_type=AuditEventType.TOOL_CALL_ERROR,
                    user_id=user.id,
                    api_key_id=api_key.id if api_key else None,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    server_id=server.id,
                    tool_name=tool_name,
                    response_status=str(exc.status_code),
                    latency_ms=latency_ms,
                    extra={"error": str(exc), "fallback": True},
                )
                # Continue to next candidate (fallback)

        raise HTTPException(
            status_code=502,
            detail=f"All servers failed for tool '{tool_ref}'. "
                   f"Last error: {last_error}",
        )

    # ── Internals ─────────────────────────────────────────────────────────────

    @staticmethod
    def _parse_tool_ref(ref: str) -> tuple[str | None, str]:
        """Split "server-slug/tool-name" → (slug, name). Pure name → (None, name)."""
        if "/" in ref:
            parts = ref.split("/", 1)
            return parts[0], parts[1]
        return None, ref

    async def _resolve_candidates(
        self,
        server_slug: str | None,
        tool_name: str,
    ) -> list[tuple[MCPServer, Tool]]:
        """
        Return ordered list of (server, tool) pairs that can handle this tool.
        Ordered by trust_score descending (best-first).
        """
        query = (
            select(MCPServer, Tool)
            .join(Tool, Tool.server_id == MCPServer.id)
            .where(
                MCPServer.status == ServerStatus.ACTIVE,
                Tool.name == tool_name,
            )
        )

        if server_slug:
            query = query.where(MCPServer.slug == server_slug)

        query = query.order_by(MCPServer.trust_score.desc())
        result = await self.db.execute(query)
        return list(result.all())
