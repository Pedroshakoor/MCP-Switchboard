from __future__ import annotations
from datetime import datetime
from pydantic import BaseModel
from mcp_hub.models.audit import AuditEventType


class AuditLogRead(BaseModel):
    id: int
    event_type: AuditEventType
    user_id: int | None
    api_key_id: int | None
    ip_address: str | None
    server_id: int | None
    tool_name: str | None
    request_summary: str | None
    response_status: str | None
    latency_ms: int | None
    created_at: datetime

    model_config = {"from_attributes": True}
