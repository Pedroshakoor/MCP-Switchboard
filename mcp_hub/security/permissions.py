"""
mcp_hub/security/permissions.py
────────────────────────────────
Per-tool / per-server permission enforcement.

Decision logic (in order):
  1. Is the tool marked is_dangerous and the user is not admin?  → Deny
  2. Is there an explicit ToolPermission row for this principal?  → Use it
  3. Is the server marked with default_allow=False?              → Deny
  4. Otherwise                                                   → Allow
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.models.tool import Tool, ToolPermission
from mcp_hub.models.user import APIKey, User, UserRole


async def is_tool_allowed(
    *,
    db: AsyncSession,
    user: User,
    api_key: APIKey | None,
    server_id: int,
    tool_name: str,
    default_allow: bool = True,
) -> tuple[bool, str]:
    """
    Check whether the calling principal may invoke `tool_name` on `server_id`.

    Returns:
        (allowed: bool, reason: str)
    """
    # Admins bypass all permission checks
    if user.role == UserRole.ADMIN:
        return True, "admin bypass"

    # Load the tool row
    result = await db.execute(
        select(Tool).where(Tool.server_id == server_id, Tool.name == tool_name)
    )
    tool = result.scalar_one_or_none()
    if tool is None:
        return False, "tool not found"

    # Dangerous tools require explicit allow
    if tool.is_dangerous:
        explicit = await _get_explicit_permission(db, tool.id, user.id, api_key)
        if explicit is None:
            return False, "dangerous tool requires explicit permission"
        return explicit.allowed, f"explicit permission: {explicit.reason or 'set'}"

    # Check for explicit override (either direction)
    explicit = await _get_explicit_permission(db, tool.id, user.id, api_key)
    if explicit is not None:
        return explicit.allowed, f"explicit permission: {explicit.reason or 'set'}"

    # Fall back to server default
    return default_allow, "server default"


async def _get_explicit_permission(
    db: AsyncSession,
    tool_id: int,
    user_id: int,
    api_key: APIKey | None,
) -> ToolPermission | None:
    """Return the most specific explicit permission, if any."""
    # API key takes precedence over user-level permission
    if api_key:
        result = await db.execute(
            select(ToolPermission).where(
                ToolPermission.tool_id == tool_id,
                ToolPermission.api_key_id == api_key.id,
            )
        )
        perm = result.scalar_one_or_none()
        if perm:
            return perm

    # User-level permission
    result = await db.execute(
        select(ToolPermission).where(
            ToolPermission.tool_id == tool_id,
            ToolPermission.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()
