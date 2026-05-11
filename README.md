# ⚡ MCP Hub

**The universal registry, smart router, and security layer for the entire MCP ecosystem.**

Connect once. Access everything.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-green.svg)](https://fastapi.tiangolo.com)
[![MCP SDK](https://img.shields.io/badge/MCP-SDK-purple.svg)](https://modelcontextprotocol.io)
[![Docker](https://img.shields.io/badge/Docker-ready-blue.svg)](Dockerfile)

---

> **The MCP ecosystem is exploding** — hundreds of servers, scattered across GitHub repos, Discord servers, and blog posts. Every agent needs a different config. There's no single place to discover, trust, or route them.
>
> **MCP Hub changes that.**

---

## What is MCP Hub?

MCP Hub is the **central nervous system** for all MCP (Model Context Protocol) servers:

| Layer | What it does |
|---|---|
| **Registry** | Discover, search, and manage every MCP server in one place |
| **Smart Router** | One MCP connection gives access to *all* backend servers |
| **Security** | Per-tool permissions, API keys, scopes, rate limiting, full audit log |
| **Marketplace** | Beautiful web UI to browse, rate, and one-click install servers |
| **AI Recommender** | Describe your task → get the best servers suggested automatically |

## Architecture

```mermaid
graph TB
    subgraph Clients
        C1[Claude Desktop]
        C2[Cursor / Windsurf]
        C3[Custom Agent]
        C4[REST Client]
    end

    subgraph "MCP Hub (this project)"
        GW[Smart Proxy<br/>POST /api/v1/proxy/mcp]
        REG[Registry API<br/>GET /api/v1/servers]
        AUTH[Auth Layer<br/>JWT + API Keys]
        PERM[Permissions<br/>Per-tool ACL]
        AUDIT[Audit Log<br/>Immutable]
        HEALTH[Health Monitor<br/>Background]
        AI[AI Recommender<br/>Task → Servers]
        WEB[Web Dashboard<br/>HTMX + Tailwind]
    end

    subgraph "Backend MCP Servers"
        S1[GitHub MCP]
        S2[Filesystem MCP]
        S3[Browser MCP]
        S4[Database MCP]
        SN[... any MCP server]
    end

    C1 -->|MCP over HTTP| GW
    C2 -->|MCP over HTTP| GW
    C3 -->|REST API| REG
    C4 -->|REST API| REG

    GW --> AUTH
    AUTH --> PERM
    PERM --> S1
    PERM --> S2
    PERM --> S3
    PERM --> S4
    PERM --> SN

    PERM --> AUDIT
    HEALTH -.->|checks| S1
    HEALTH -.->|checks| S2

    REG --> WEB
    AI --> REG
```

## Quickstart

### One-command local setup

```bash
# Clone and start
git clone https://github.com/Pedroshakoor/MCP-Switchboard
cd MCP-Switchboard
cp .env.example .env

# Run with Docker (recommended)
docker compose up

# Or run locally (Python 3.11+)
pip install -r requirements.txt
uvicorn mcp_hub.main:app --reload
```

Open **http://localhost:8000** — you're live.

Default admin credentials: `admin@localhost` / `changeme`
**Change these immediately** — see `.env.example`.

### Using the hub from Claude Desktop

```json
{
  "mcpServers": {
    "mcp-hub": {
      "url": "http://localhost:8000/api/v1/proxy/mcp",
      "headers": {
        "X-API-Key": "hub_your_api_key_here"
      }
    }
  }
}
```

That's it. Claude now has access to every server registered in your hub.

---

## Features

### Registry API

```bash
# Register a server
curl -X POST http://localhost:8000/api/v1/servers \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "slug": "github",
    "name": "GitHub MCP Server",
    "transport": "stdio",
    "command": "npx",
    "command_args": ["-y", "@modelcontextprotocol/server-github"],
    "tags": ["github", "git"],
    "category": "github"
  }'

# Search servers
curl "http://localhost:8000/api/v1/servers?q=github&category=git"

# List all available tools
curl http://localhost:8000/api/v1/proxy/tools
```

### Smart Tool Routing

```bash
# Call a tool via the proxy (auto-routes to best server)
curl -X POST http://localhost:8000/api/v1/proxy/call \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "tool": "github/search_repositories",
    "arguments": { "query": "mcp server" }
  }'

# Or without server prefix — hub picks the best one
curl -X POST http://localhost:8000/api/v1/proxy/call \
  -d '{ "tool": "search_repositories", "arguments": { "query": "mcp" } }'
```

### AI Server Recommendations

```bash
curl -X POST http://localhost:8000/api/v1/recommend \
  -H "Content-Type: application/json" \
  -d '{ "task": "I want to search GitHub repos and create issues", "top_k": 3 }'
```

```json
[
  { "server": { "name": "GitHub MCP", "slug": "github" }, "score": 0.95, "reason": "matching tools: search_repositories, create_issue" },
  { "server": { "name": "Browser MCP", "slug": "browser" }, "score": 0.12, "reason": "keyword match" }
]
```

### API Keys + Scopes

```bash
# Create an API key with limited scopes
curl -X POST http://localhost:8000/api/v1/auth/api-keys \
  -H "Authorization: Bearer $TOKEN" \
  -d '{ "name": "my-agent", "scopes": ["registry:read", "proxy:call"] }'

# Scopes available:
#   registry:read   — browse servers
#   registry:write  — register/update servers
#   proxy:call      — invoke tools via proxy
#   admin:*         — full admin access
```

---

## API Reference

Full interactive docs at **http://localhost:8000/api/docs** (Swagger UI) and `/api/redoc`.

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `GET` | `/api/v1/servers` | None | List/search MCP servers |
| `POST` | `/api/v1/servers` | Required | Register a new server |
| `GET` | `/api/v1/servers/{slug}` | None | Get server details |
| `PATCH` | `/api/v1/servers/{slug}` | Owner/Admin | Update server |
| `DELETE` | `/api/v1/servers/{slug}` | Owner/Admin | Delete server |
| `POST` | `/api/v1/servers/{slug}/rate` | Required | Rate a server |
| `POST` | `/api/v1/servers/{slug}/sync-tools` | Required | Pull tools from live server |
| `POST` | `/api/v1/proxy/call` | Required | Invoke a tool |
| `GET` | `/api/v1/proxy/tools` | None | List all tools |
| `POST` | `/api/v1/proxy/mcp` | Required | **MCP protocol endpoint** |
| `POST` | `/api/v1/recommend` | None | AI server recommendations |
| `POST` | `/api/v1/auth/register` | None | Create account |
| `POST` | `/api/v1/auth/login` | None | Get JWT token |
| `GET` | `/api/v1/auth/me` | Required | Get current user |
| `POST` | `/api/v1/auth/api-keys` | Required | Create API key |
| `DELETE` | `/api/v1/auth/api-keys/{id}` | Required | Revoke API key |

---

## Configuration

All configuration via environment variables (see `.env.example`):

```bash
SECRET_KEY=your-secret-key-here          # App secret
JWT_SECRET_KEY=your-jwt-secret           # JWT signing key
DATABASE_URL=sqlite+aiosqlite:///./db    # SQLite (dev) or PostgreSQL (prod)
BOOTSTRAP_ADMIN_EMAIL=admin@example.com  # First admin user
BOOTSTRAP_ADMIN_PASSWORD=changeme        # ⚠ CHANGE THIS
RATE_LIMIT_RPM=60                        # Rate limit per minute
HEALTH_CHECK_INTERVAL=60                 # Health check frequency (seconds)
AI_BACKEND=mock                          # "mock" or "openai"
```

### Production with PostgreSQL

```bash
# Add to .env
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/mcp_hub

# Run with postgres profile
docker compose --profile postgres up
```

---

## Adding a New MCP Server

### Via web UI

1. Go to **http://localhost:8000** → Create Account → Dashboard → Add Server

### Via API

```bash
curl -X POST http://localhost:8000/api/v1/servers \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d @examples/github_mcp.json
```

### Example configs

See [`examples/`](examples/) for ready-to-use JSON configs for:
- `github_mcp.json` — GitHub MCP Server
- `filesystem_mcp.json` — Filesystem MCP Server
- `browser_mcp.json` — Browser/Puppeteer MCP Server
- `claude_desktop_config.json` — Claude Desktop connection examples

---

## Deployment

### Docker (recommended)

```bash
# Build and run
docker build -t mcp-hub .
docker run -p 8000:8000 \
  -e SECRET_KEY=your-secret \
  -e JWT_SECRET_KEY=your-jwt-secret \
  -v mcp-hub-data:/app/data \
  mcp-hub
```

### Railway / Render / Fly.io

```bash
# Set environment variables in your platform's dashboard
# Then deploy with:
railway up
# or
render deploy
```

### Running tests

```bash
pip install -r requirements.txt
pytest tests/ -v
```

---

## Project Structure

```
mcp-hub/
├── mcp_hub/
│   ├── main.py              # FastAPI app + lifespan
│   ├── config.py            # Settings (Pydantic)
│   ├── database.py          # Async SQLAlchemy setup
│   ├── models/              # ORM models (server, tool, user, audit)
│   ├── schemas/             # Pydantic request/response schemas
│   ├── registry/            # Server registry (REST API + service)
│   ├── proxy/               # Smart router + MCP client + dispatcher
│   ├── security/            # Auth, permissions, audit log
│   ├── health/              # Background health monitor
│   ├── ai/                  # AI recommendation engine
│   └── web/                 # HTMX dashboard routes
├── templates/               # Jinja2 HTML templates
├── static/                  # CSS + JS
├── alembic/                 # DB migrations
├── examples/                # Example server configs
└── tests/                   # Pytest test suite
```

---

## Phase 2 Roadmap

- [ ] **Composition Templates** — pre-made tool chains (e.g. "research + write + publish")
- [ ] **Local-first mode** — run everything offline, sync optionally
- [ ] **Community submissions** — moderation queue + voting
- [ ] **Export/Import registry** — backup and share your registry
- [ ] **WebSocket transport** — for real-time MCP servers
- [ ] **Server analytics dashboard** — usage graphs, error rates
- [ ] **OAuth2 login** — GitHub, Google sign-in
- [ ] **Server sandboxing** — Docker-in-Docker isolation for untrusted servers
- [ ] **Multi-region** — distributed hub with edge routing

---

## Contributing

We welcome contributions! See [CONTRIBUTING.md](CONTRIBUTING.md) for:
- Development setup
- Code style guide
- How to add new MCP server examples
- How to submit the first moderation queue PR

---

## Security

- All passwords hashed with bcrypt
- API keys hashed with HMAC-SHA256 (never stored in plaintext)
- JWT tokens with configurable expiry
- Per-tool permission ACL
- Immutable audit log for every tool call and auth event
- Rate limiting per API key
- CORS configured per environment

Found a security issue? Please reach out on X [@pedroshakoor](https://x.com/pedroshakoor) or file a private security report — do not open a public issue.

---

## License

MIT © 2025 Pedro Shakoor

---

<p align="center">
  Built with ❤️ for the MCP ecosystem &nbsp;·&nbsp;
  <a href="https://modelcontextprotocol.io">Model Context Protocol</a>
</p>
