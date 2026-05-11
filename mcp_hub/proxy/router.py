"""
mcp_hub/proxy/router.py
────────────────────────
REST API routes for the Smart MCP Proxy.

  POST /api/v1/proxy/call         — invoke a tool (unified entry point)
  GET  /api/v1/proxy/tools        — list all tools across all active servers
  GET  /api/v1/proxy/mcp          — MCP-over-HTTP endpoint (the hub itself as an MCP server)
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.database import get_db
from mcp_hub.models.server import MCPServer, ServerStatus
from mcp_hub.models.tool import Tool
from mcp_hub.models.user import APIKey, User
from mcp_hub.proxy.dispatcher import ToolDispatcher
from mcp_hub.security.auth import get_current_user

router = APIRouter(prefix="/api/v1/proxy", tags=["Proxy"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class ToolCallRequest(BaseModel):
    tool: str  # "server-slug/tool-name" or just "tool-name"
    arguments: dict[str, Any] = {}


class ToolCallResponse(BaseModel):
    result: Any
    server: str
    tool: str
    latency_ms: int


class ToolEntry(BaseModel):
    server_slug: str
    server_name: str
    tool_name: str
    description: str | None
    is_dangerous: bool
    input_schema: str | None


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post("/call", response_model=ToolCallResponse, summary="Invoke a tool on any registered MCP server")
async def call_tool(
    body: ToolCallRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    dispatcher = ToolDispatcher(db)
    outcome = await dispatcher.dispatch(
        tool_ref=body.tool,
        arguments=body.arguments,
        user=current_user,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return ToolCallResponse(
        result=outcome.result,
        server=outcome.server_slug,
        tool=outcome.tool_name,
        latency_ms=outcome.latency_ms,
    )


@router.get("/tools", response_model=list[ToolEntry], summary="List all tools across active servers")
async def list_all_tools(
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(MCPServer, Tool)
        .join(Tool, Tool.server_id == MCPServer.id)
        .where(MCPServer.status == ServerStatus.ACTIVE)
        .order_by(MCPServer.trust_score.desc(), Tool.name.asc())
    )
    rows = result.all()
    return [
        ToolEntry(
            server_slug=server.slug,
            server_name=server.name,
            tool_name=tool.name,
            description=tool.description,
            is_dangerous=tool.is_dangerous,
            input_schema=tool.input_schema,
        )
        for server, tool in rows
    ]


@router.post("/mcp", summary="MCP-over-HTTP endpoint — the hub itself as an MCP server")
async def hub_as_mcp_server(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Exposes the MCP Hub as a single MCP server.

    Agents that connect here get access to ALL tools across ALL active registered
    servers, with automatic routing, permissions, and audit logging.

    Implements the MCP JSON-RPC protocol over HTTP POST.
    """
    body = await request.json()
    method = body.get("method")
    params = body.get("params", {})
    req_id = body.get("id", 1)

    def _ok(result: Any) -> dict:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    def _err(code: int, msg: str) -> dict:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": msg}}

    if method == "initialize":
        return _ok({
            "protocolVersion": "2024-11-05",
            "serverInfo": {"name": "MCP Hub", "version": "0.1.0"},
            "capabilities": {"tools": {"listChanged": False}},
        })

    if method == "tools/list":
        result = await db.execute(
            select(MCPServer, Tool)
            .join(Tool, Tool.server_id == MCPServer.id)
            .where(MCPServer.status == ServerStatus.ACTIVE)
            .order_by(MCPServer.trust_score.desc(), Tool.name.asc())
        )
        rows = result.all()
        tools = []
        for server, tool in rows:
            import json as _json
            tools.append({
                "name": f"{server.slug}/{tool.name}",
                "description": (
                    f"[{server.name}] {tool.description or ''}"
                ).strip(),
                "inputSchema": _json.loads(tool.input_schema or "{}"),
            })
        return _ok({"tools": tools})

    if method == "tools/call":
        tool_ref = params.get("name", "")
        arguments = params.get("arguments", {})
        dispatcher = ToolDispatcher(db)
        try:
            outcome = await dispatcher.dispatch(
                tool_ref=tool_ref,
                arguments=arguments,
                user=current_user,
                ip_address=request.client.host if request.client else None,
                user_agent=request.headers.get("user-agent"),
            )
            return _ok({
                "content": [{"type": "text", "text": str(outcome.result)}],
                "isError": False,
            })
        except HTTPException as exc:
            return _err(-32000, exc.detail)

    return _err(-32601, f"Method not found: {method}")
