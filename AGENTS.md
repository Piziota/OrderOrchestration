# AGENTS.md: rules for every AI coding agent and every human on this repo

Read this file fully before changing anything. Then read `docs/SYSTEM_DESIGN.md` and pick a task from `TASKS.md`.

## What this project is

An AI agent for order planning and supplier sourcing, built at the Grok Build Hackathon Vienna (Dec 2026).

A customer order comes in. Grok splits it into raw materials. One material agent per material finds suppliers. Mazed phones each supplier and asks for price, delivery date and payment terms. Grok compares the quotes. A human buyer picks one supplier per material. The purchase order and its payment go into an escrow contract on Avalanche (Fuji testnet), and the payment is released when delivery is confirmed. A team view shows who works on which order, flags materials that several orders share, and keeps shared supplier quotes and notes.

## Repo map

| Path | What | Workstream |
| --- | --- | --- |
| `api/app/main.py` | HTTP endpoints | backend |
| `api/app/agents/pipeline.py` | Every agent step, order in to paid | grok |
| `api/app/integrations/grok.py` | Grok prompts and client | grok |
| `api/app/integrations/mazed.py` | Call script, Mazed client, webhook parsing | mazed |
| `api/app/integrations/avalanche.py` | Contract client | avalanche |
| `api/app/models.py` | **Data contracts** (single source of truth) | all |
| `api/app/store.py` | Memory or Supabase storage | backend |
| `api/tests/test_flow.py` | Mock end-to-end tests | all |
| `contracts/OrderEscrow.sol` | Escrow smart contract | avalanche |
| `supabase/schema.sql` | Database tables | backend |
| `web/` | Next.js dashboard | web |
| `docs/` | Design, data contracts, setup, demo script | all |
| `TASKS.md` | Task board: what to do next and who owns it | all |

## Commands

```bash
# backend
cd api && pip install -r requirements.txt
pytest -q                          # must pass before every commit
uvicorn app.main:app --reload      # http://localhost:8000/docs

# web
cd web && npm install
npm run dev                        # http://localhost:3000
npm run build                      # must pass before every commit to web/
```

Everything runs offline by default: `MOCK_GROK`, `MOCK_MAZED` and `MOCK_CHAIN` default to `true`, and storage is in memory when `SUPABASE_URL` is empty.

## How to work

1. **Pick one task** from `TASKS.md` with status `todo`. Set its owner to your name or agent name and status to `doing` in your first commit.
2. **Branch** as `<stream>/<task-id>`, for example `mazed/MAZED-2`. Keep each branch to one task.
3. **Stay in your lane.** Change files in your workstream. If you must touch another stream's file, keep the change minimal and say so in the commit message.
4. **Contracts first.** If you change a shape in `api/app/models.py`, update `docs/DATA_CONTRACTS.md` and `web/lib/types.ts` in the same commit.
5. **Keep mock mode working.** Every real integration must keep its mock path. `pytest -q` must pass with all mocks on.
6. **Test.** Add or update a test in `api/tests/` for backend changes. Run `npm run build` for web changes.
7. **Finish.** Set the task to `done` in `TASKS.md`, open a pull request to `main` with what changed and how you tested it.
8. **Leave TODOs findable.** Use `TODO(<stream>-stream): ...` so `grep -rn "TODO(" .` lists open work.

## Hard rules

- **Never commit secrets.** API keys and private keys live only in `.env` (gitignored) and in the hosting platform's environment variables. `.env.example` lists names with empty values.
- **Never call real suppliers.** In real call mode, Mazed may only dial numbers in `ALLOWED_CALL_NUMBERS` (team phones). `mazed.start_call` enforces this; do not remove the check.
- **Testnet only.** Avalanche work uses Fuji and a wallet created for this project. Never a wallet with real funds.
- **No silent stack changes.** Python 3.11+ with FastAPI for the backend, Next.js 15 with TypeScript for the web. Ask before adding a framework or a paid service.
- **Small commits, clear messages:** `mazed: parse webhook payload (MAZED-3)`.

## Definition of done for any task

- Acceptance criteria in `TASKS.md` are met.
- `cd api && pytest -q` passes; `cd web && npm run build` passes if web changed.
- Mock mode still runs the full flow from order to paid.
- Docs updated if behaviour or data shapes changed.

## Where to find things

- Architecture, flow, agents, API: `docs/SYSTEM_DESIGN.md`
- Every JSON shape: `docs/DATA_CONTRACTS.md` and `api/app/models.py`
- Accounts, keys, deployment: `docs/SETUP.md`
- The 90-second demo: `docs/DEMO.md`
