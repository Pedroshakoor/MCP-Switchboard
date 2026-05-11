"""
mcp_hub/models/audit.py
───────────────────────
Immutable audit log for all tool calls and auth events.
"""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from mcp_hub.database import Base


class AuditEventType(str, enum.Enum):
    # Auth
    AUTH_LOGIN = "auth.login"
    AUTH_LOGOUT = "auth.logout"
    AUTH_FAILED = "auth.failed"
    AUTH_KEY_CREATED = "auth.key_created"
    AUTH_KEY_REVOKED = "auth.key_revoked"

    # Registry
    SERVER_REGISTERED = "registry.server_registered"
    SERVER_UPDATED = "registry.server_updated"
    SERVER_DELETED = "registry.server_deleted"
    SERVER_BANNED = "registry.server_banned"

    # Proxy / tool calls
    TOOL_CALL = "proxy.tool_call"
    TOOL_CALL_DENIED = "proxy.tool_call_denied"
    TOOL_CALL_ERROR = "proxy.tool_call_error"

    # Rate limiting
    RATE_LIMITED = "security.rate_limited"


class AuditLog(Base):
    """
    Write-only audit log.  Never update or delete rows here.
    Use append-only access patterns.
    """
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_type: Mapped[AuditEventType] = mapped_column(Enum(AuditEventType), index=True)

    # Who
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    api_key_id: Mapped[int | None] = mapped_column(ForeignKey("api_keys.id"))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(512))

    # What
    server_id: Mapped[int | None] = mapped_column(ForeignKey("mcp_servers.id"))
    tool_name: Mapped[str | None] = mapped_column(String(256))
    # Truncated request summary (no secrets)
    request_summary: Mapped[str | None] = mapped_column(Text)
    response_status: Mapped[str | None] = mapped_column(String(32))
    latency_ms: Mapped[int | None] = mapped_column(Integer)

    # Extra JSON context
    extra: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    def __repr__(self) -> str:
        return f"<AuditLog {self.event_type} user={self.user_id} @ {self.created_at}>"
