"""
mcp_hub/models/tool.py
──────────────────────
ORM models for tools exposed by MCP servers, and per-tool permissions.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mcp_hub.database import Base


class Tool(Base):
    """A single tool exposed by an MCP server."""
    __tablename__ = "tools"
    __table_args__ = (UniqueConstraint("server_id", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    server_id: Mapped[int] = mapped_column(
        ForeignKey("mcp_servers.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    # JSON Schema for input parameters (stored as text)
    input_schema: Mapped[str | None] = mapped_column(Text)
    # Comma-separated capability tags: read, write, execute, network, filesystem
    capabilities: Mapped[str | None] = mapped_column(String(512))
    is_dangerous: Mapped[bool] = mapped_column(Boolean, default=False)
    call_count: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Relationships
    server: Mapped["MCPServer"] = relationship("MCPServer", back_populates="tools")  # type: ignore[name-defined]
    permissions: Mapped[list["ToolPermission"]] = relationship(
        "ToolPermission", back_populates="tool", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Tool {self.name!r} server={self.server_id}>"


class ToolPermission(Base):
    """
    Granular permission grant: which API key / user is allowed to call
    a specific tool on a specific server.

    If no ToolPermission row exists for a (principal, tool), the hub
    falls back to the server-level default_allow flag.
    """
    __tablename__ = "tool_permissions"
    __table_args__ = (
        UniqueConstraint("tool_id", "api_key_id"),
        UniqueConstraint("tool_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tool_id: Mapped[int] = mapped_column(
        ForeignKey("tools.id", ondelete="CASCADE"), index=True
    )
    # Either api_key_id OR user_id must be set (not both)
    api_key_id: Mapped[int | None] = mapped_column(
        ForeignKey("api_keys.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    allowed: Mapped[bool] = mapped_column(Boolean, default=True)
    reason: Mapped[str | None] = mapped_column(String(512))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    tool: Mapped["Tool"] = relationship("Tool", back_populates="permissions")
