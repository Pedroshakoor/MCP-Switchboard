"""
mcp_hub/registry/auth_router.py
────────────────────────────────
User accounts + API key management.

  POST /api/v1/auth/register
  POST /api/v1/auth/login
  GET  /api/v1/auth/me
  POST /api/v1/auth/api-keys
  GET  /api/v1/auth/api-keys
  DELETE /api/v1/auth/api-keys/{key_id}
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.database import get_db
from mcp_hub.models.audit import AuditEventType
from mcp_hub.models.user import APIKey, User, UserRole
from mcp_hub.schemas.user import (
    APIKeyCreate,
    APIKeyRead,
    TokenResponse,
    UserCreate,
    UserLogin,
    UserRead,
)
from mcp_hub.security.audit import log_event
from mcp_hub.security.auth import (
    create_access_token,
    get_current_user,
    hash_api_key,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new user account",
)
async def register(
    payload: UserCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    # Check uniqueness
    result = await db.execute(
        select(User).where(
            (User.email == payload.email) | (User.username == payload.username)
        )
    )
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Email or username already in use")

    user = User(
        email=payload.email,
        username=payload.username,
        hashed_password=hash_password(payload.password),
        display_name=payload.display_name,
        role=UserRole.USER,
    )
    db.add(user)
    await db.flush()
    await log_event(
        db,
        event_type=AuditEventType.AUTH_LOGIN,
        user_id=user.id,
        ip_address=request.client.host if request.client else None,
        extra={"action": "register"},
    )
    return user


@router.post("/login", response_model=TokenResponse, summary="Log in and receive a JWT")
async def login(
    payload: UserLogin,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.email == payload.email))
    user = result.scalar_one_or_none()

    if not user or not verify_password(payload.password, user.hashed_password):
        await log_event(
            db,
            event_type=AuditEventType.AUTH_FAILED,
            ip_address=request.client.host if request.client else None,
            extra={"email": payload.email},
        )
        raise HTTPException(status_code=401, detail="Invalid credentials")

    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")

    user.last_login = datetime.now(timezone.utc)
    token, expires_in = create_access_token(user.id, user.role)

    await log_event(
        db,
        event_type=AuditEventType.AUTH_LOGIN,
        user_id=user.id,
        ip_address=request.client.host if request.client else None,
    )

    return TokenResponse(access_token=token, expires_in=expires_in)


@router.get("/me", response_model=UserRead, summary="Get current user profile")
async def me(current_user: User = Depends(get_current_user)):
    return current_user


@router.post(
    "/api-keys",
    response_model=APIKeyRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new API key",
)
async def create_api_key(
    payload: APIKeyCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    raw_key = APIKey.generate_raw_key()
    prefix = raw_key[:7]  # "hub_xxx"

    expires_at = None
    if payload.expires_days:
        expires_at = datetime.now(timezone.utc) + timedelta(days=payload.expires_days)

    api_key = APIKey(
        user_id=current_user.id,
        name=payload.name,
        key_prefix=prefix,
        hashed_key=hash_api_key(raw_key),
        scopes=",".join(payload.scopes),
        expires_at=expires_at,
    )
    db.add(api_key)
    await db.flush()

    await log_event(
        db,
        event_type=AuditEventType.AUTH_KEY_CREATED,
        user_id=current_user.id,
        api_key_id=api_key.id,
        ip_address=request.client.host if request.client else None,
        extra={"name": payload.name},
    )

    # Return with raw key (only time it's visible)
    key_read = APIKeyRead.model_validate(api_key)
    key_read.raw_key = raw_key
    return key_read


@router.get("/api-keys", response_model=list[APIKeyRead], summary="List your API keys")
async def list_api_keys(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(APIKey)
        .where(APIKey.user_id == current_user.id, APIKey.is_active == True)
        .order_by(APIKey.created_at.desc())
    )
    return list(result.scalars().all())


@router.delete(
    "/api-keys/{key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke an API key",
)
async def revoke_api_key(
    key_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(APIKey).where(
            APIKey.id == key_id,
            APIKey.user_id == current_user.id,
        )
    )
    api_key = result.scalar_one_or_none()
    if not api_key:
        raise HTTPException(status_code=404, detail="API key not found")

    api_key.is_active = False
    await log_event(
        db,
        event_type=AuditEventType.AUTH_KEY_REVOKED,
        user_id=current_user.id,
        api_key_id=api_key.id,
        ip_address=request.client.host if request.client else None,
    )
