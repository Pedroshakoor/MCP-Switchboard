"""
mcp_hub/security/audit.py
─────────────────────────
Helper to append immutable audit log entries.
All writes are fire-and-forget via background tasks where possible.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.models.audit import AuditEventType, AuditLog


async def log_event(
    db: AsyncSession,
    *,
    event_type: AuditEventType,
    user_id: int | None = None,
    api_key_id: int | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    server_id: int | None = None,
    tool_name: str | None = None,
    request_summary: str | None = None,
    response_status: str | None = None,
    latency_ms: int | None = None,
    extra: dict | None = None,
) -> None:
    """Append a single audit log row.  Never raises — audit failures must not block requests."""
    try:
        entry = AuditLog(
            event_type=event_type,
            user_id=user_id,
            api_key_id=api_key_id,
            ip_address=ip_address,
            user_agent=user_agent,
            server_id=server_id,
            tool_name=tool_name,
            request_summary=request_summary,
            response_status=response_status,
            latency_ms=latency_ms,
            extra=json.dumps(extra) if extra else None,
            created_at=datetime.now(timezone.utc),
        )
        db.add(entry)
        await db.flush()
    except Exception:
        pass  # Audit failures are silently swallowed to protect the main flow
