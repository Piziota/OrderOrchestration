# AGENTS.md: rules for every AI coding agent and every human on this repo

Read this file fully before changing anything. Then read `docs/SYSTEM_DESIGN.md` and pick a task from `TASKS.md`.

## What this project is

An AI agent for order planning and supplier sourcing, built at the Grok Build Hackathon Vienna (Dec 2026).

A customer order comes in. Grok splits it into raw materials. One material agent per material finds suppliers. Mazed phones each supplier and asks for price, delivery date and payment terms. Grok compares the quotes. A human buyer picks one supplier per material. The purchase order and its payment go into an escrow contract on Avalanche (Fuji testnet), and the payment is released when delivery is confirmed. A team view shows who works on which order, flags materials that several orders share, and keeps shared supplier quotes and notes. A "Club orders" view shows every buyer which supplier each order line goes to, and lets the team put lines from several orders at the same supplier into one order and one parcel.

## How the product's agents work together

This is the flow the product must follow. Build every feature to fit it.

```
Order ─▶ 1. Master agent ─▶ 2. Material agents ─▶ 3. Human approval ─▶ 4. Mazed calls ─▶ 5. Compare ─▶ 6. Pick ─▶ 7. Order + escrow
          (Grok)              (Grok, one each)       (buyer, gate)         (one by one)       (Grok)       (buyer)     (Avalanche)
```

1. **Master agent (Grok) gives every material agent its own instructions.** It reads the order and splits it into raw materials. For each material it writes a separate brief, different for every agent:
   - **What to look for:** the type of supplier (e.g. "steel service centre with cold-rolled sheet, cut to size").
   - **Specs:** the exact technical requirement the supplier must confirm: dimensions, grade, tolerances, strength, finish, certificates (e.g. "8 mm diameter, tensile strength 1000 kg, zinc plated").
   - **Quantity and needed-by date.**
2. **Material agents (Grok, one per material, in parallel) find suppliers and their phone numbers.** Each agent works only from its own brief. It first checks our purchase history for suppliers we already bought this material from, then uses Grok web search to find new ones. For every supplier it returns name, **phone number from the supplier's own website**, location and source URL. Up to `SUPPLIERS_PER_MATERIAL` (default 10) per material, known suppliers first.
3. **Human approval gate. Nothing is called before a person approves.** The order stops at status `awaiting_approval`. The buyer sees, per material: the spec, the brief and the supplier list (phone, source link, previous orders). The buyer can edit the spec, remove or add suppliers and change the call order, then approves the order. The approval and who gave it go into the activity feed. Edits by the buyer override what Grok proposed.
4. **Mazed calls the approved suppliers one by one.** After approval the backend hands Mazed the approved list per material and Mazed calls the suppliers in the approved order, one call at a time (`MAZED_MAX_CONCURRENT_CALLS=1`), up to `MAX_CALLS_PER_MATERIAL`. The call script is `mazed.CALL_SCRIPT`: requirement and spec → can you supply it? → price → delivery time → payment terms → minimum order → quote validity → read back. Answers come back as structured fields (`docs/DATA_CONTRACTS.md`, Call result).
5. **Compare (Grok):** rank the quotes per material with team notes and our history; suppliers who cannot meet the spec go last and cannot be picked.
6. **Pick (buyer):** one supplier per material.
7. **Order and escrow (Avalanche):** one purchase order per material, payment released on delivery.

Rules that follow from this flow:
- **Never start a Mazed call for an order that is not approved.** The approval check belongs in the backend, not only in the dashboard.
- **Specs travel unchanged** from the material (after any buyer edit) into every call job and the call script.
- **Every agent and every human step writes an activity row** (`actor_type` agent or human).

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
| `web/app/shipping/page.tsx` | Club orders: who orders what from where, one parcel per supplier | web |
| `mazed/mazed-calls.json` | Mazed canvas project (voice agent Sophie) | mazed |
| `docs/MAZED.md` | How the Mazed agent reads and writes Supabase | mazed |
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
