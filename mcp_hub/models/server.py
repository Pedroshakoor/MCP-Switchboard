"""
mcp_hub/models/server.py
────────────────────────
ORM models for MCP server registry entries.
"""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mcp_hub.database import Base


class ServerStatus(str, enum.Enum):
    PENDING = "pending"       # Submitted, not yet verified
    ACTIVE = "active"         # Healthy and reachable
    DEGRADED = "degraded"     # Reachable but returning errors
    OFFLINE = "offline"       # Health check failing
    BANNED = "banned"         # Removed by moderator


class TransportType(str, enum.Enum):
    STDIO = "stdio"           # Local process via stdin/stdout
    SSE = "sse"               # HTTP Server-Sent Events
    WEBSOCKET = "websocket"   # WebSocket (Phase 2)


class MCPServer(Base):
    """A registered MCP server in the hub."""
    __tablename__ = "mcp_servers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    long_description: Mapped[str | None] = mapped_column(Text)

    # Connection
    transport: Mapped[TransportType] = mapped_column(
        Enum(TransportType), default=TransportType.SSE
    )
    endpoint_url: Mapped[str | None] = mapped_column(String(2048))
    # For STDIO transports: command + args stored as JSON string
    command: Mapped[str | None] = mapped_column(String(512))
    command_args: Mapped[str | None] = mapped_column(Text)  # JSON array

    # Metadata
    version: Mapped[str | None] = mapped_column(String(64))
    author: Mapped[str | None] = mapped_column(String(256))
    author_url: Mapped[str | None] = mapped_column(String(2048))
    homepage_url: Mapped[str | None] = mapped_column(String(2048))
    repository_url: Mapped[str | None] = mapped_column(String(2048))
    icon_url: Mapped[str | None] = mapped_column(String(2048))
    license: Mapped[str | None] = mapped_column(String(64))

    # Classification
    category: Mapped[str | None] = mapped_column(String(128))
    is_official: Mapped[bool] = mapped_column(Boolean, default=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False)
    trust_score: Mapped[float] = mapped_column(Float, default=0.0)

    # Status + health
    status: Mapped[ServerStatus] = mapped_column(
        Enum(ServerStatus), default=ServerStatus.PENDING, index=True
    )
    last_health_check: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    health_check_latency_ms: Mapped[int | None] = mapped_column(Integer)

    # Stats
    install_count: Mapped[int] = mapped_column(Integer, default=0)
    call_count: Mapped[int] = mapped_column(Integer, default=0)

    # Ownership
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    tools: Mapped[list["Tool"]] = relationship(
        "Tool", back_populates="server", cascade="all, delete-orphan"
    )
    tags: Mapped[list["ServerTag"]] = relationship(
        "ServerTag", back_populates="server", cascade="all, delete-orphan"
    )
    ratings: Mapped[list["ServerRating"]] = relationship(
        "ServerRating", back_populates="server", cascade="all, delete-orphan"
    )
    owner: Mapped["User | None"] = relationship("User", back_populates="servers")  # type: ignore[name-defined]

    def __repr__(self) -> str:
        return f"<MCPServer {self.slug!r} status={self.status}>"


class ServerTag(Base):
    """Many-to-many tag association for MCP servers."""
    __tablename__ = "server_tags"
    __table_args__ = (UniqueConstraint("server_id", "tag"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("mcp_servers.id", ondelete="CASCADE"))
    tag: Mapped[str] = mapped_column(String(64), index=True)

    server: Mapped["MCPServer"] = relationship("MCPServer", back_populates="tags")


class ServerRating(Base):
    """User ratings for MCP servers (1–5 stars)."""
    __tablename__ = "server_ratings"
    __table_args__ = (UniqueConstraint("server_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("mcp_servers.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    score: Mapped[int] = mapped_column(Integer)  # 1–5
    review: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    server: Mapped["MCPServer"] = relationship("MCPServer", back_populates="ratings")
