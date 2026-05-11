"""
mcp_hub/schemas/server.py
─────────────────────────
Pydantic schemas for MCP server registration and responses.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, HttpUrl, field_validator

from mcp_hub.models.server import ServerStatus, TransportType


# ── Input schemas ─────────────────────────────────────────────────────────────

class ServerCreate(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=256)]
    slug: Annotated[str, Field(min_length=2, max_length=128, pattern=r"^[a-z0-9-]+$")]
    description: str | None = None
    long_description: str | None = None

    transport: TransportType = TransportType.SSE
    endpoint_url: str | None = None
    command: str | None = None
    command_args: list[str] | None = None

    version: str | None = None
    author: str | None = None
    author_url: str | None = None
    homepage_url: str | None = None
    repository_url: str | None = None
    icon_url: str | None = None
    license: str | None = None
    category: str | None = None
    tags: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, v: list[str]) -> list[str]:
        return [t.lower().strip() for t in v if t.strip()]

    @field_validator("endpoint_url", "author_url", "homepage_url", "repository_url", "icon_url")
    @classmethod
    def validate_urls(cls, v: str | None) -> str | None:
        return v  # HttpUrl validation happens implicitly through FastAPI


class ServerUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    long_description: str | None = None
    transport: TransportType | None = None
    endpoint_url: str | None = None
    command: str | None = None
    command_args: list[str] | None = None
    version: str | None = None
    author: str | None = None
    author_url: str | None = None
    homepage_url: str | None = None
    repository_url: str | None = None
    icon_url: str | None = None
    license: str | None = None
    category: str | None = None
    tags: list[str] | None = None


# ── Output schemas ────────────────────────────────────────────────────────────

class TagRead(BaseModel):
    tag: str

    model_config = {"from_attributes": True}


class ToolSummary(BaseModel):
    id: int
    name: str
    description: str | None
    is_dangerous: bool
    call_count: int

    model_config = {"from_attributes": True}


class ServerRead(BaseModel):
    id: int
    slug: str
    name: str
    description: str | None
    long_description: str | None
    transport: TransportType
    endpoint_url: str | None
    version: str | None
    author: str | None
    author_url: str | None
    homepage_url: str | None
    repository_url: str | None
    icon_url: str | None
    license: str | None
    category: str | None
    is_official: bool
    is_featured: bool
    trust_score: float
    status: ServerStatus
    last_health_check: datetime | None
    health_check_latency_ms: int | None
    install_count: int
    call_count: int
    tags: list[TagRead]
    tools: list[ToolSummary]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ServerList(BaseModel):
    items: list[ServerRead]
    total: int
    page: int
    page_size: int
    pages: int


class ServerSearchParams(BaseModel):
    q: str | None = None
    category: str | None = None
    tags: list[str] = Field(default_factory=list)
    status: ServerStatus | None = None
    transport: TransportType | None = None
    is_official: bool | None = None
    is_featured: bool | None = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    sort_by: str = "trust_score"  # trust_score | install_count | created_at
    sort_dir: str = "desc"
