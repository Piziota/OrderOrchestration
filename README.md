# Order Agent (OrderOrchestration)

An AI agent for order planning and supplier sourcing. Built at the **Grok Build Hackathon Vienna**, December 2026.

**Grok** plans the order and finds suppliers · **Mazed** phones the suppliers · a **buyer** picks · payment is simulated per purchase order · a **team view** shows who works on what and shares quotes and lessons across orders.

**Live:** dashboard https://order-orchestration-web-amber.vercel.app · API https://order-orchestration-api-umber.vercel.app/docs

## Run it (mock mode)

Follow [local setup](docs/SETUP.md#local-run) to create a buyer token and start both services. Sign in, draft an order, approve its material list, select quotes and confirm each delivery individually. See [Mazed readiness](docs/SETUP.md#mazed-readiness) before enabling any calls.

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
| Onchain agents (Avalanche) | Deferred. Payments are simulated |
