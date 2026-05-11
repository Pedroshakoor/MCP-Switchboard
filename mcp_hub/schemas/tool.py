from __future__ import annotations
from datetime import datetime
from pydantic import BaseModel


class ToolCreate(BaseModel):
    name: str
    description: str | None = None
    input_schema: dict | None = None
    capabilities: list[str] | None = None
    is_dangerous: bool = False


class ToolRead(BaseModel):
    id: int
    server_id: int
    name: str
    description: str | None
    input_schema: str | None  # raw JSON string
    capabilities: str | None
    is_dangerous: bool
    call_count: int
    created_at: datetime

    model_config = {"from_attributes": True}
