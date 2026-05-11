"""
mcp_hub/ai/router.py
─────────────────────
AI recommendation endpoint.

  POST /api/v1/recommend   — given a task, return best MCP servers
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from mcp_hub.ai.recommender import MCPRecommender
from mcp_hub.database import get_db
from mcp_hub.schemas.server import ServerRead

router = APIRouter(prefix="/api/v1/recommend", tags=["AI Recommender"])


class RecommendRequest(BaseModel):
    task: str = Field(min_length=5, max_length=1000, description="Free-text task description")
    top_k: int = Field(default=5, ge=1, le=20)


class RecommendedItem(BaseModel):
    server: ServerRead
    score: float
    reason: str
    matching_tools: list[str]


@router.post("", response_model=list[RecommendedItem], summary="Recommend MCP servers for a task")
async def recommend(
    body: RecommendRequest,
    db: AsyncSession = Depends(get_db),
):
    recommender = MCPRecommender(db)
    results = await recommender.recommend(body.task, top_k=body.top_k)
    return [
        RecommendedItem(
            server=r.server,
            score=r.score,
            reason=r.reason,
            matching_tools=r.matching_tools,
        )
        for r in results
    ]
