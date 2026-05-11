"""Tests for the MCP server registry API."""

from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_register_server(client: AsyncClient, admin_token: str):
    resp = await client.post(
        "/api/v1/servers",
        json={
            "slug": "test-server",
            "name": "Test Server",
            "description": "A test MCP server",
            "transport": "sse",
            "endpoint_url": "http://localhost:9999",
            "tags": ["test", "demo"],
            "category": "testing",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["slug"] == "test-server"
    assert data["status"] == "pending"
    assert len(data["tags"]) == 2


@pytest.mark.asyncio
async def test_register_duplicate_slug(client: AsyncClient, admin_token: str):
    payload = {"slug": "dup-server", "name": "Dup", "transport": "sse"}
    await client.post("/api/v1/servers", json=payload, headers={"Authorization": f"Bearer {admin_token}"})
    resp = await client.post("/api/v1/servers", json=payload, headers={"Authorization": f"Bearer {admin_token}"})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_list_servers_unauthenticated(client: AsyncClient, admin_token: str):
    # Register a server first
    await client.post(
        "/api/v1/servers",
        json={"slug": "public-server", "name": "Public", "transport": "sse"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    # List is public
    resp = await client.get("/api/v1/servers")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert "total" in data


@pytest.mark.asyncio
async def test_get_server_by_slug(client: AsyncClient, admin_token: str):
    await client.post(
        "/api/v1/servers",
        json={"slug": "detail-server", "name": "Detail", "transport": "sse"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    resp = await client.get("/api/v1/servers/detail-server")
    assert resp.status_code == 200
    assert resp.json()["slug"] == "detail-server"


@pytest.mark.asyncio
async def test_get_server_not_found(client: AsyncClient):
    resp = await client.get("/api/v1/servers/nonexistent")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_update_server(client: AsyncClient, admin_token: str):
    await client.post(
        "/api/v1/servers",
        json={"slug": "update-server", "name": "Update Me", "transport": "sse"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    resp = await client.patch(
        "/api/v1/servers/update-server",
        json={"description": "Updated description"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["description"] == "Updated description"


@pytest.mark.asyncio
async def test_delete_server(client: AsyncClient, admin_token: str):
    await client.post(
        "/api/v1/servers",
        json={"slug": "delete-server", "name": "Delete Me", "transport": "sse"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    resp = await client.delete(
        "/api/v1/servers/delete-server",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 204
    # Verify gone
    resp = await client.get("/api/v1/servers/delete-server")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_search_by_query(client: AsyncClient, admin_token: str):
    await client.post(
        "/api/v1/servers",
        json={
            "slug": "github-mcp",
            "name": "GitHub MCP",
            "description": "GitHub integration for MCP",
            "transport": "sse",
            "category": "github",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    resp = await client.get("/api/v1/servers?q=github")
    assert resp.status_code == 200
