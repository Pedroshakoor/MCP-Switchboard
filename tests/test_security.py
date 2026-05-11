"""Tests for authentication and API key management."""

from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_register_user(client: AsyncClient):
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "newuser@test.com",
            "username": "newuser",
            "password": "securepass123",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["email"] == "newuser@test.com"
    assert "hashed_password" not in data


@pytest.mark.asyncio
async def test_register_duplicate_email(client: AsyncClient):
    payload = {"email": "dup@test.com", "username": "dup1", "password": "pass123456"}
    await client.post("/api/v1/auth/register", json=payload)
    payload["username"] = "dup2"
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_login_success(client: AsyncClient):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "login@test.com", "username": "loginuser", "password": "pass123456"},
    )
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "login@test.com", "password": "pass123456"},
    )
    assert resp.status_code == 200
    assert "access_token" in resp.json()


@pytest.mark.asyncio
async def test_login_wrong_password(client: AsyncClient):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "wrongpw@test.com", "username": "wrongpw", "password": "correct123"},
    )
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "wrongpw@test.com", "password": "wrongpassword"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_me_endpoint(client: AsyncClient, user_token: str):
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {user_token}"})
    assert resp.status_code == 200
    assert resp.json()["email"] == "user@test.com"


@pytest.mark.asyncio
async def test_me_unauthenticated(client: AsyncClient):
    resp = await client.get("/api/v1/auth/me")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_create_and_use_api_key(client: AsyncClient, user_token: str):
    # Create key
    resp = await client.post(
        "/api/v1/auth/api-keys",
        json={"name": "my-key", "scopes": ["registry:read"]},
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["raw_key"].startswith("hub_")

    raw_key = data["raw_key"]

    # Use the key to access /me
    resp = await client.get("/api/v1/auth/me", headers={"X-API-Key": raw_key})
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_revoke_api_key(client: AsyncClient, user_token: str):
    resp = await client.post(
        "/api/v1/auth/api-keys",
        json={"name": "revoke-me"},
        headers={"Authorization": f"Bearer {user_token}"},
    )
    key_id = resp.json()["id"]
    raw_key = resp.json()["raw_key"]

    # Revoke
    resp = await client.delete(
        f"/api/v1/auth/api-keys/{key_id}",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp.status_code == 204

    # Key should no longer work
    resp = await client.get("/api/v1/auth/me", headers={"X-API-Key": raw_key})
    assert resp.status_code == 401
