"""
mcp_hub/ai/recommender.py
──────────────────────────
AI-powered MCP server recommendation engine.

Given a free-text task description, returns the best MCP servers to use.

Two backends:
  - "mock"   — fast keyword/TF-IDF scoring (no API key needed)
  - "openai" — uses the Anthropic/OpenAI API for semantic matching
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.config import get_settings
from mcp_hub.models.server import MCPServer, ServerStatus
from mcp_hub.models.tool import Tool

settings = get_settings()


class RecommendedServer:
    def __init__(
        self,
        server: MCPServer,
        score: float,
        reason: str,
        matching_tools: list[str],
    ) -> None:
        self.server = server
        self.score = score
        self.reason = reason
        self.matching_tools = matching_tools


class MCPRecommender:
    """Recommends MCP servers for a given task description."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def recommend(
        self, task: str, top_k: int = 5
    ) -> list[RecommendedServer]:
        """Return up to top_k recommended servers for the given task."""
        if settings.ai_backend == "openai":
            return await self._recommend_openai(task, top_k)
        return await self._recommend_mock(task, top_k)

    # ── Mock / keyword backend ────────────────────────────────────────────────

    async def _recommend_mock(
        self, task: str, top_k: int
    ) -> list[RecommendedServer]:
        """
        Simple TF-IDF-inspired keyword scorer.
        No external API required.
        """
        # Load all active servers with their tools
        result = await self.db.execute(
            select(MCPServer)
            .where(MCPServer.status == ServerStatus.ACTIVE)
            .options(selectinload(MCPServer.tools), selectinload(MCPServer.tags))
        )
        servers = list(result.scalars().unique().all())

        task_tokens = _tokenize(task)
        scored: list[RecommendedServer] = []

        for server in servers:
            score, reason, matching_tools = _score_server(server, task_tokens)
            if score > 0:
                # Boost by trust score (0–100 → 0–0.5 bonus multiplier)
                trust_bonus = 1 + (server.trust_score / 200)
                scored.append(RecommendedServer(
                    server=server,
                    score=round(score * trust_bonus, 3),
                    reason=reason,
                    matching_tools=matching_tools,
                ))

        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:top_k]

    # ── OpenAI backend (Phase 2) ──────────────────────────────────────────────

    async def _recommend_openai(
        self, task: str, top_k: int
    ) -> list[RecommendedServer]:
        """
        Use an LLM to semantically match the task against server descriptions.
        Falls back to mock on error.
        """
        try:
            import openai  # type: ignore
        except ImportError:
            return await self._recommend_mock(task, top_k)

        try:
            # Build a compact server list for the prompt
            result = await self.db.execute(
                select(MCPServer)
                .where(MCPServer.status == ServerStatus.ACTIVE)
                .options(selectinload(MCPServer.tools))
            )
            servers = list(result.scalars().unique().all())

            server_summaries = "\n".join(
                f"- {s.slug}: {s.name} — {s.description or 'no description'} "
                f"(tools: {', '.join(t.name for t in s.tools[:5])})"
                for s in servers
            )

            client = openai.AsyncOpenAI(api_key=settings.openai_api_key)
            response = await client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are an MCP server recommender. "
                            f"Given a task, recommend the top {top_k} most relevant "
                            "server slugs from the list below. "
                            "Reply with a JSON array of slugs, most relevant first."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Task: {task}\n\nAvailable servers:\n{server_summaries}"
                        ),
                    },
                ],
                response_format={"type": "json_object"},
                temperature=0,
            )

            import json
            data = json.loads(response.choices[0].message.content or "{}")
            slugs: list[str] = data.get("servers", [])[:top_k]

            slug_to_server = {s.slug: s for s in servers}
            recommendations = []
            for slug in slugs:
                if slug in slug_to_server:
                    srv = slug_to_server[slug]
                    recommendations.append(RecommendedServer(
                        server=srv,
                        score=1.0,
                        reason="AI recommendation",
                        matching_tools=[t.name for t in srv.tools[:3]],
                    ))
            return recommendations

        except Exception:
            # Fall back to mock on any OpenAI error
            return await self._recommend_mock(task, top_k)


# ── Helpers ───────────────────────────────────────────────────────────────────

_STOP_WORDS = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "is", "it", "i", "my", "me", "we", "us", "how", "what",
    "can", "do", "use", "using", "want", "need", "help",
}


def _tokenize(text: str) -> Counter:
    tokens = re.findall(r"[a-z]+", text.lower())
    return Counter(t for t in tokens if t not in _STOP_WORDS and len(t) > 2)


def _score_server(
    server: MCPServer,
    task_tokens: Counter,
) -> tuple[float, str, list[str]]:
    """
    Score a server against a tokenized task query.
    Returns (score, reason_string, matching_tool_names).
    """
    server_text = " ".join(filter(None, [
        server.name,
        server.description,
        server.category,
        server.author,
        " ".join(t.tag for t in server.tags),
        " ".join(t.name + " " + (t.description or "") for t in server.tools),
    ]))
    server_tokens = _tokenize(server_text)

    # Count overlapping tokens
    overlap = sum(
        min(task_tokens[tok], server_tokens[tok])
        for tok in task_tokens
        if tok in server_tokens
    )

    if overlap == 0:
        return 0.0, "", []

    # TF-IDF-like score: normalize by task length
    score = overlap / math.sqrt(sum(task_tokens.values()))

    # Find matching tool names
    matching_tools = [
        t.name
        for t in server.tools
        if any(tok in _tokenize(t.name + " " + (t.description or "")) for tok in task_tokens)
    ][:3]

    reason_parts = []
    if matching_tools:
        reason_parts.append(f"matching tools: {', '.join(matching_tools)}")
    if server.category and any(
        tok in _tokenize(server.category) for tok in task_tokens
    ):
        reason_parts.append(f"category: {server.category}")

    reason = "; ".join(reason_parts) or "keyword match"
    return score, reason, matching_tools
