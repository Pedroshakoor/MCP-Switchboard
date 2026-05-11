# ─── MCP Hub — Production Dockerfile ─────────────────────────────────────────
# Multi-stage build: builder → runtime (minimal image)

# ── Stage 1: builder ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /app

# Install build deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy and install Python dependencies into a virtualenv
COPY requirements.txt .
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
RUN pip install --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# ── Stage 2: runtime ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

LABEL org.opencontainers.image.title="MCP Hub"
LABEL org.opencontainers.image.description="Universal MCP Registry, Router, and Security Layer"
LABEL org.opencontainers.image.source="https://github.com/your-org/mcp-hub"

# Security: run as non-root
RUN groupadd -r mcphub && useradd -r -g mcphub mcphub

WORKDIR /app

# Runtime libs only (libpq for psycopg2 / asyncpg)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 curl \
    && rm -rf /var/lib/apt/lists/*

# Copy virtualenv from builder
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy application source
COPY --chown=mcphub:mcphub . .

# Create data directory for SQLite volume
RUN mkdir -p /app/data && chown mcphub:mcphub /app/data

USER mcphub

EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
  CMD curl -f http://localhost:8000/health || exit 1

# Default: run migrations then start server
CMD ["sh", "-c", "alembic upgrade head && uvicorn mcp_hub.main:app --host 0.0.0.0 --port 8000"]
