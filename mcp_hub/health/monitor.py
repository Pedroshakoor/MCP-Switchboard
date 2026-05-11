"""
mcp_hub/health/monitor.py
──────────────────────────
Background health monitor.

Runs as an asyncio task on a configurable interval and updates
each active/degraded MCP server's status and latency.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.config import get_settings
from mcp_hub.database import AsyncSessionFactory
from mcp_hub.models.server import MCPServer, ServerStatus, TransportType
from mcp_hub.proxy.mcp_client import MCPClientManager

logger = logging.getLogger(__name__)
settings = get_settings()


class HealthMonitor:
    """
    Async background task that periodically health-checks all
    non-STDIO registered MCP servers.
    """

    def __init__(self) -> None:
        self._client = MCPClientManager(timeout=10.0)
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        """Schedule the monitor loop as a background asyncio task."""
        self._task = asyncio.create_task(self._loop(), name="health-monitor")
        logger.info(
            "Health monitor started (interval=%ds)", settings.health_check_interval
        )

    def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()

    async def _loop(self) -> None:
        while True:
            try:
                await self._run_checks()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception("Health monitor error: %s", exc)
            await asyncio.sleep(settings.health_check_interval)

    async def _run_checks(self) -> None:
        async with AsyncSessionFactory() as db:
            result = await db.execute(
                select(MCPServer).where(
                    MCPServer.status.in_([
                        ServerStatus.ACTIVE,
                        ServerStatus.DEGRADED,
                        ServerStatus.PENDING,
                    ]),
                    # Skip STDIO — we can't health-check those remotely
                    MCPServer.transport != TransportType.STDIO,
                    MCPServer.endpoint_url.is_not(None),
                )
            )
            servers = list(result.scalars().all())

        logger.debug("Running health checks on %d servers", len(servers))

        for server in servers:
            await self._check_one(server)

    async def _check_one(self, server: MCPServer) -> None:
        healthy, latency_ms = await self._client.health_check(server)

        async with AsyncSessionFactory() as db:
            # Re-fetch inside its own session to avoid stale state
            result = await db.execute(
                select(MCPServer).where(MCPServer.id == server.id)
            )
            srv = result.scalar_one_or_none()
            if not srv:
                return

            srv.last_health_check = datetime.now(timezone.utc)
            srv.health_check_latency_ms = latency_ms

            prev_status = srv.status
            if healthy:
                srv.status = ServerStatus.ACTIVE
            elif srv.status == ServerStatus.ACTIVE:
                srv.status = ServerStatus.DEGRADED
            else:
                srv.status = ServerStatus.OFFLINE

            if prev_status != srv.status:
                logger.info(
                    "Server %r status: %s → %s (latency=%dms)",
                    srv.slug, prev_status, srv.status, latency_ms,
                )

            await db.commit()


# Singleton
_monitor: HealthMonitor | None = None


def get_monitor() -> HealthMonitor:
    global _monitor
    if _monitor is None:
        _monitor = HealthMonitor()
    return _monitor
