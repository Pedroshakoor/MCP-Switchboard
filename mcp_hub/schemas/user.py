from __future__ import annotations
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field
from mcp_hub.models.user import UserRole


class UserCreate(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    password: str = Field(min_length=8)
    display_name: str | None = None


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserRead(BaseModel):
    id: int
    email: str
    username: str
    display_name: str | None
    avatar_url: str | None
    role: UserRole
    is_active: bool
    is_verified: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds


class APIKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    scopes: list[str] = Field(
        default=["registry:read"],
        description="Allowed scopes: registry:read, registry:write, proxy:call, admin:*",
    )
    expires_days: int | None = Field(default=None, ge=1, le=365)


class APIKeyRead(BaseModel):
    id: int
    name: str
    key_prefix: str
    scopes: str
    is_active: bool
    last_used: datetime | None
    expires_at: datetime | None
    created_at: datetime
    # Raw key only returned on creation
    raw_key: str | None = None

    model_config = {"from_attributes": True}
