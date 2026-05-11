"""
mcp_hub/proxy/mcp_client.py
────────────────────────────
Thin async wrapper around the MCP Python SDK for talking to backend servers.

Supports:
  - SSE transport (HTTP-based MCP servers)
  - STDIO transport (local process servers)

Each MCPServer record gets its own client instance managed by MCPClientManager.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

from mcp_hub.models.server import MCPServer, TransportType


class MCPCallError(Exception):
    """Raised when a tool call to a backend MCP server fails."""
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


class MCPClientManager:
    """
    Stateless helper for making one-shot calls to MCP backend servers.
    For production use, consider pooling persistent connections.
    """

    def __init__(self, timeout: float = 30.0) -> None:
        self.timeout = timeout

    # ── Tool listing ──────────────────────────────────────────────────────────

    async def list_tools(self, server: MCPServer) -> list[dict]:
        """
        Fetch the list of tools from a live MCP server.
        Returns raw dicts matching MCP ToolInfo shape.
        """
        if server.transport == TransportType.SSE:
            return await self._list_tools_sse(server)
        elif server.transport == TransportType.STDIO:
            return await self._list_tools_stdio(server)
        else:
            raise MCPCallError(f"Transport {server.transport} not supported yet")

    async def _list_tools_sse(self, server: MCPServer) -> list[dict]:
        """Call tools/list via HTTP POST (MCP-over-HTTP JSON-RPC)."""
        assert server.endpoint_url
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/list",
            "params": {},
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                server.endpoint_url.rstrip("/") + "/",
                json=payload,
                headers={"Accept": "application/json"},
            )
            resp.raise_for_status()
            data = resp.json()

        if "error" in data:
            raise MCPCallError(f"MCP error: {data['error']}")
        return data.get("result", {}).get("tools", [])

    async def _list_tools_stdio(self, server: MCPServer) -> list[dict]:
        """Spawn a local STDIO process, send initialize + tools/list, then kill it."""
        cmd_args = json.loads(server.command_args or "[]")
        full_cmd = [server.command] + cmd_args if server.command else cmd_args
        if not full_cmd:
            raise MCPCallError("STDIO server has no command configured")

        proc = await asyncio.create_subprocess_exec(
            *full_cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            # MCP initialize
            init_msg = json.dumps({
                "jsonrpc": "2.0", "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "mcp-hub", "version": "0.1.0"},
                },
            }) + "\n"
            proc.stdin.write(init_msg.encode())  # type: ignore
            await proc.stdin.drain()  # type: ignore

            # Read initialize response
            raw = await asyncio.wait_for(proc.stdout.readline(), timeout=10.0)  # type: ignore
            if not raw:
                raise MCPCallError("No response from STDIO server on initialize")

            # tools/list
            list_msg = json.dumps({
                "jsonrpc": "2.0", "id": 2,
                "method": "tools/list",
                "params": {},
            }) + "\n"
            proc.stdin.write(list_msg.encode())  # type: ignore
            await proc.stdin.drain()  # type: ignore

            raw = await asyncio.wait_for(proc.stdout.readline(), timeout=10.0)  # type: ignore
            data = json.loads(raw.decode())
            if "error" in data:
                raise MCPCallError(f"MCP error: {data['error']}")
            return data.get("result", {}).get("tools", [])
        finally:
            proc.kill()
            await proc.wait()

    # ── Tool invocation ───────────────────────────────────────────────────────

    async def call_tool(
        self,
        server: MCPServer,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> Any:
        """
        Invoke a tool on a backend MCP server.
        Returns the raw result from the server.
        """
        if server.transport == TransportType.SSE:
            return await self._call_tool_sse(server, tool_name, arguments)
        elif server.transport == TransportType.STDIO:
            return await self._call_tool_stdio(server, tool_name, arguments)
        else:
            raise MCPCallError(f"Transport {server.transport} not supported yet")

    async def _call_tool_sse(
        self,
        server: MCPServer,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> Any:
        assert server.endpoint_url
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                resp = await client.post(
                    server.endpoint_url.rstrip("/") + "/",
                    json=payload,
                    headers={"Accept": "application/json"},
                )
                resp.raise_for_status()
            except httpx.TimeoutException as exc:
                raise MCPCallError(f"Server timed out: {exc}", 504)
            except httpx.HTTPStatusError as exc:
                raise MCPCallError(
                    f"Server returned HTTP {exc.response.status_code}", 502
                )
            data = resp.json()

        if "error" in data:
            err = data["error"]
            raise MCPCallError(
                f"Tool error [{err.get('code', -1)}]: {err.get('message', 'unknown')}",
                400,
            )
        return data.get("result")

    async def _call_tool_stdio(
        self,
        server: MCPServer,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> Any:
        cmd_args = json.loads(server.command_args or "[]")
        full_cmd = [server.command] + cmd_args if server.command else cmd_args
        if not full_cmd:
            raise MCPCallError("STDIO server has no command configured")

        proc = await asyncio.create_subprocess_exec(
            *full_cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            # initialize
            init_msg = json.dumps({
                "jsonrpc": "2.0", "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "mcp-hub", "version": "0.1.0"},
                },
            }) + "\n"
            proc.stdin.write(init_msg.encode())  # type: ignore
            await proc.stdin.drain()  # type: ignore
            await asyncio.wait_for(proc.stdout.readline(), timeout=10.0)  # type: ignore

            # tools/call
            call_msg = json.dumps({
                "jsonrpc": "2.0", "id": 2,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            }) + "\n"
            proc.stdin.write(call_msg.encode())  # type: ignore
            await proc.stdin.drain()  # type: ignore

            raw = await asyncio.wait_for(proc.stdout.readline(), timeout=self.timeout)  # type: ignore
            data = json.loads(raw.decode())

            if "error" in data:
                err = data["error"]
                raise MCPCallError(
                    f"Tool error [{err.get('code', -1)}]: {err.get('message', 'unknown')}",
                    400,
                )
            return data.get("result")
        finally:
            proc.kill()
            await proc.wait()

    # ── Health check ──────────────────────────────────────────────────────────

    async def health_check(self, server: MCPServer) -> tuple[bool, int]:
        """
        Ping the server.  Returns (is_healthy, latency_ms).
        """
        import time
        t0 = time.monotonic()
        try:
            tools = await self.list_tools(server)
            latency_ms = int((time.monotonic() - t0) * 1000)
            return len(tools) >= 0, latency_ms  # even 0 tools is a valid response
        except Exception:
            latency_ms = int((time.monotonic() - t0) * 1000)
            return False, latency_ms
