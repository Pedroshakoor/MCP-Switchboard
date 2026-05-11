"""Tests for the smart proxy / MCP hub endpoint."""

from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_list_all_tools_empty(client: AsyncClient):
    """Tool list should return empty list when no active servers."""
    resp = await client.get("/api/v1/proxy/tools")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_call_tool_unauthenticated(client: AsyncClient):
    resp = await client.post(
        "/api/v1/proxy/call",
        json={"tool": "some-server/some-tool", "arguments": {}},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_call_nonexistent_tool(client: AsyncClient, user_token: str):
    resp = await client.post(
        "/api/v1/proxy/call",
        json={"tool": "nonexistent-server/no-tool", "arguments": {}},
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_mcp_initialize(client: AsyncClient, user_token: str):
    """Hub MCP endpoint should respond to initialize correctly."""
    resp = await client.post(
        "/api/v1/proxy/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0.0.1"},
            },
        },
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["result"]["serverInfo"]["name"] == "MCP Hub"


@pytest.mark.asyncio
async def test_mcp_tools_list(client: AsyncClient, user_token: str):
    """Hub MCP endpoint tools/list should return empty list initially."""
    resp = await client.post(
        "/api/v1/proxy/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {},
        },
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "tools" in data["result"]


@pytest.mark.asyncio
async def test_mcp_unknown_method(client: AsyncClient, user_token: str):
    resp = await client.post(
        "/api/v1/proxy/mcp",
        json={"jsonrpc": "2.0", "id": 3, "method": "unknown/method", "params": {}},
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["error"]["code"] == -32601
