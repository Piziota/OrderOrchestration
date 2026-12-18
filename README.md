# Order Agent (OrderOrchestration)

An AI agent for order planning and supplier sourcing. Built at the **Grok Build Hackathon Vienna**, December 2026.

**Grok** plans the order and finds suppliers · **Mazed** phones the suppliers · a **buyer** picks · **Avalanche** holds the payment until delivery · a **team view** shows who works on what and shares quotes and lessons across orders.

**Live:** dashboard https://order-orchestration-web-amber.vercel.app · API https://order-orchestration-api-umber.vercel.app/docs

## Run it (mock mode, no keys needed)

```bash
cd api && pip install -r requirements.txt && pytest -q
uvicorn app.main:app --reload          # API on :8000, docs at /docs

cd web && npm install && npm run dev   # dashboard on :3000
```

Create an order on the dashboard and follow it from planning to paid.

## Repo

| Folder | What |
| --- | --- |
| `api/` | FastAPI backend: agent pipeline, Grok / Mazed / Avalanche clients |
| `web/` | Next.js dashboard: orders, comparison, team board |
| `contracts/` | `OrderEscrow.sol` for Avalanche Fuji |
| `supabase/` | Database schema |
| `docs/` | System design, data contracts, setup, demo script |

## Working on it

Humans and AI coding agents follow the same rules: start with [`AGENTS.md`](AGENTS.md), then take a task from [`TASKS.md`](TASKS.md). Claude Code reads [`CLAUDE.md`](CLAUDE.md) automatically.

## Hackathon challenges

| Challenge | Where it shows |
| --- | --- |
| Mazed: best voice call agent | Supplier calls with a fixed 5-question script, results as structured quotes |
| Imploa (Beyond the Terminal): shared workspace for a team and its AI agents | Team board, overlap alerts, shared quotes and notes, human + agent activity feed; built in Imploa |
| Onchain agents (Avalanche) | Order agent writes purchase orders and escrow to `OrderEscrow` on Fuji |
