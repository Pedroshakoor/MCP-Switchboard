# Contributing to MCP Hub

Thank you for helping build the universal MCP registry!

## Development Setup

```bash
git clone https://github.com/Pedroshakoor/MCP-Switchboard
cd MCP-Switchboard
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
cp .env.example .env
uvicorn mcp_hub.main:app --reload
```

## Code Style

- Python 3.11+, type hints everywhere
- `ruff` for linting (`pip install ruff && ruff check .`)
- `black` for formatting (`pip install black && black .`)
- No unused imports, no bare `except`

## Adding a New MCP Server to the Examples

1. Copy `examples/github_mcp.json` as a template
2. Fill in all fields (slug must be unique and lowercase with hyphens)
3. Add it to the `examples/` directory
4. Submit a PR — it will be reviewed and then imported to the live hub

## Running Tests

```bash
pytest tests/ -v --asyncio-mode=auto
```

## Submitting a PR

1. Fork the repo and create a branch: `git checkout -b feat/my-feature`
2. Make your changes with tests
3. Ensure `pytest` passes and `ruff check .` has no errors
4. Open a PR against `main` with a clear description

## Areas We Need Help With

- [ ] More example server configs in `examples/`
- [ ] OAuth2 login (GitHub, Google)
- [ ] Server sandboxing (Phase 2)
- [ ] i18n for the dashboard
- [ ] Performance: connection pooling for the MCP proxy
- [ ] Tests: increase coverage to 80%+

## Code of Conduct

Be kind, be constructive, be curious. We're all building this together.
