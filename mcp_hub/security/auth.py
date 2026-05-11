"""
mcp_hub/security/auth.py
────────────────────────
Authentication helpers:
  - Password hashing with bcrypt
  - JWT access tokens
  - API key hashing + verification
  - FastAPI dependencies for getting the current user / checking scopes
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, APIKeyHeader
import bcrypt
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.config import get_settings
from mcp_hub.database import get_db
from mcp_hub.models.user import APIKey, User, UserRole

settings = get_settings()

# ── Password hashing (bcrypt directly — passlib is unmaintained) ──────────────
# bcrypt has a hard 72-byte limit on input — we truncate explicitly
_BCRYPT_MAX = 72


def hash_password(password: str) -> str:
    pw_bytes = password.encode("utf-8")[:_BCRYPT_MAX]
    return bcrypt.hashpw(pw_bytes, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    pw_bytes = plain.encode("utf-8")[:_BCRYPT_MAX]
    try:
        return bcrypt.checkpw(pw_bytes, hashed.encode("utf-8"))
    except ValueError:
        return False


# ── API key hashing (SHA-256 HMAC — faster than bcrypt for keys) ──────────────
def hash_api_key(raw_key: str) -> str:
    """Hash a raw API key for storage."""
    return hmac.new(
        settings.secret_key.encode(),
        raw_key.encode(),
        hashlib.sha256,
    ).hexdigest()


def verify_api_key(raw_key: str, stored_hash: str) -> bool:
    expected = hash_api_key(raw_key)
    return hmac.compare_digest(expected, stored_hash)


# ── JWT tokens ────────────────────────────────────────────────────────────────
def create_access_token(user_id: int, role: str) -> tuple[str, int]:
    """
    Create a signed JWT.
    Returns (token_string, expires_in_seconds).
    """
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.access_token_expire_minutes
    )
    payload = {
        "sub": str(user_id),
        "role": role,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, settings.access_token_expire_minutes * 60


def _decode_token(token: str) -> dict:
    try:
        return jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


# ── FastAPI security schemes ──────────────────────────────────────────────────
_bearer_scheme = HTTPBearer(auto_error=False)
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def _resolve_user_from_jwt(
    token: str, db: AsyncSession
) -> User:
    payload = _decode_token(token)
    user_id: str | None = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid token payload")
    result = await db.execute(select(User).where(User.id == int(user_id)))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or inactive")
    return user


async def _resolve_user_from_api_key(
    raw_key: str, db: AsyncSession
) -> tuple[User, APIKey]:
    prefix = raw_key[:7] if len(raw_key) >= 7 else raw_key
    result = await db.execute(
        select(APIKey).where(APIKey.key_prefix == prefix, APIKey.is_active == True)
    )
    keys = result.scalars().all()
    for api_key in keys:
        if verify_api_key(raw_key, api_key.hashed_key):
            # Check expiry
            if api_key.expires_at and api_key.expires_at < datetime.now(timezone.utc):
                raise HTTPException(status_code=401, detail="API key expired")
            # Load owner
            user_result = await db.execute(select(User).where(User.id == api_key.user_id))
            user = user_result.scalar_one_or_none()
            if not user or not user.is_active:
                raise HTTPException(status_code=401, detail="API key owner inactive")
            # Update last_used (fire and forget — no await flush needed)
            api_key.last_used = datetime.now(timezone.utc)
            return user, api_key
    raise HTTPException(status_code=401, detail="Invalid API key")


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    api_key_header: Annotated[str | None, Security(_api_key_header)],
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Resolve the calling user from either:
      - Bearer JWT token, or
      - X-API-Key header.
    Raises 401 if neither is provided or valid.
    """
    if credentials:
        return await _resolve_user_from_jwt(credentials.credentials, db)
    if api_key_header:
        user, _ = await _resolve_user_from_api_key(api_key_header, db)
        return user
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Provide a Bearer token or X-API-Key header.",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user_optional(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    api_key_header: Annotated[str | None, Security(_api_key_header)],
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Like get_current_user but returns None instead of raising for anonymous."""
    try:
        return await get_current_user(credentials, api_key_header, db)
    except HTTPException:
        return None


def require_scope(*scopes: str):
    """
    FastAPI dependency factory — requires the current user to have ALL listed scopes.
    Admin users bypass scope checks.

    Usage:
        @router.post("/servers", dependencies=[Depends(require_scope("registry:write"))])
    """
    async def _check(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
        api_key_header: Annotated[str | None, Security(_api_key_header)],
        db: AsyncSession = Depends(get_db),
    ) -> User:
        if credentials:
            user = await _resolve_user_from_jwt(credentials.credentials, db)
            if user.role == UserRole.ADMIN:
                return user
            # JWT users get all scopes implicitly
            return user

        if api_key_header:
            user, api_key = await _resolve_user_from_api_key(api_key_header, db)
            if user.role == UserRole.ADMIN:
                return user
            key_scopes = set(api_key.scopes.split(","))
            for scope in scopes:
                if scope not in key_scopes and "admin:*" not in key_scopes:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Missing required scope: {scope}",
                    )
            return user

        raise HTTPException(status_code=401, detail="Authentication required")

    return Depends(_check)


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Dependency: reject non-admin users."""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user
