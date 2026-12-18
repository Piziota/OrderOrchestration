# System design

Full version with diagrams: https://claude.ai/artifact/FuZNR45TpuSr4g43nmY7Ay (Order Agent: System Design and Build Plan). This file is the in-repo summary that agents work from.

## Architecture

```
            Imploa AI workspace (the team + coding agents build everything in this box)
 ┌──────────────────────────────────────────────────────────────────────────────────┐
 │  web/  Dashboard (Next.js)                                                         │
 │  orders · comparison · pick · status · team board · overlaps · notes · activity    │
 │        │ REST                                              ▲ realtime / polling     │
 │        ▼                                                   │                        │
 │  api/  Backend (FastAPI) ─────────────────────────────▶ Supabase Postgres          │
 │   master agent · material agents · compare · order agent   orders, materials,      │
 │   webhook receiver · overlap check                          call_jobs, quotes,      │
 │                                                             notes, purchase_orders, │
 │                                                             overlaps, activity      │
 └──────┬───────────────────────┬──────────────────────────┬───────────────────────────┘
        │ HTTPS                 │ call jobs ▲ webhook      │ RPC
        ▼                       ▼           │              ▼
    Grok API (xAI)            Mazed ────────┘        Avalanche Fuji
    plan, search, rank        phone calls             OrderEscrow.sol
                                │
                                ▼
                     Suppliers (team phones in the demo)
```

Rule: only the backend talks to Grok, Mazed and Avalanche. Keys stay on the server.

## End-to-end flow

Order statuses: `new → planning → sourcing → awaiting_approval → sourcing → calling → comparing → awaiting_pick → ordered → shipped → delivered → paid`.


`POST /orders` runs the master agent (step 2) and stops at `sourcing`. The dashboard then calls `POST /orders/{id}/materials/{mid}/source` once per material, in parallel, so every web search gets the host's full 300 s; when all are done or failed the order moves to `awaiting_approval`. A failed search does not fail the order. `POST /orders/{id}/approve` runs steps 5b onward. See `AGENTS.md`, "How the product's agents work together".

1. **Order in.** `POST /orders` saves the order (`new`) and runs the pipeline.
2. **Plan.** Master agent: Grok turns the order into materials with canonical names and a `search_brief` per material that tells its material agent what supplier to look for (`planning`).
3. **Overlap check.** Open orders are grouped by canonical material; 2+ orders = overlap alert.
4. **Find suppliers.** One material agent per material, in parallel. It first checks `purchase_orders` for suppliers we already bought this material from (supplier history) and puts them first, then uses Grok web search (Responses API, `web_search` tool) to find new suppliers, skipping the known ones. The owner reviews and edits specifications and supplier order before approval.
5. **Reuse or call.** A quote younger than `QUOTE_REUSE_DAYS` with matching source, supplier, phone, specification, quantity, unit, material, destination, due date and unexpired validity is reused. Otherwise a `call_job` is created (`calling`). All jobs are created before any call starts.
6. **Calls.** Mazed calls each listed supplier (up to `MAX_CALLS_PER_MATERIAL`, at most `MAZED_MAX_CONCURRENT_CALLS` at once). Script in `mazed.CALL_SCRIPT`: state the requirement and exact spec → can you supply it? (no: ask closest spec, end) → price → delivery time → payment terms → minimum order → quote validity → anything else → read back, no commitment.
7. **Call results.** Mazed posts to `POST /webhooks/mazed` (mock mode calls the same handler directly). The quote is saved. When no job is `pending` or `queued`, compare runs.
8. **Compare.** Grok ranks quotes per material using team notes and our order history with each supplier; a recommended quote per material (`awaiting_pick`).
9. **Pick.** Buyer chooses one quote per material: `POST /orders/{id}/selections`.
10. **Order and escrow.** Order agent creates a batch of simulated purchase orders (`ordered`).
11. **Track and pay.** `POST /orders/{id}/status` with `shipped`, then `delivered`; each delivery simulates release for its own PO (`paid`).

## Agents

| Agent | Code | Input | Output | Tools |
| --- | --- | --- | --- | --- |
| Master: plan | `pipeline.run_order` + `grok.plan_materials` | order | materials | Grok |
| Material agent | `pipeline.prepare_material` + `pipeline.supplier_history` + `grok.find_suppliers` | one material + its search brief | known + new suppliers, call jobs or reused quotes | purchase history, Grok web search, quotes table |
| Caller | `pipeline.dispatch_call` + `mazed.start_call` | call job | call result (via webhook) | Mazed |
| Master: compare | `pipeline.compare` + `grok.rank_quotes` | quotes + notes | ranking, recommended quote | Grok |
| Overlap check | `pipeline.refresh_overlaps` | open orders | overlaps | none (plain code) |
| Order agent | `pipeline.place_orders` + `avalanche.create_order` | picks | purchase orders, tx hashes | Avalanche |

## Backend API

| Endpoint | Called by | Does |
| --- | --- | --- |
| `GET /health` | anyone | Mock switches and store type |
| `POST /orders` | web | Create order; master agent plans materials; stops at `sourcing` |
| `POST /orders/{id}/materials/{mid}/source` | web (once per material, in parallel) | One material agent: history + Grok web search; idempotent |
| `POST /orders/{id}/source` | tests, scripts | All material agents in one request |

| `POST /orders/{id}/approve` | assigned buyer | Queue approved calls |
| `POST /calls/tick` | authenticated scheduler or UI | Check timeouts and dispatch queued calls |
| `GET /orders` · `GET /orders/{id}` | web | Orders; one order with materials, calls, purchase orders |
| `GET /orders/{id}/plan` | web | Spec, brief and supplier list per material (what the buyer approves) |
| `PUT /orders/{id}/plan?buyer=` | web | Buyer edits: spec, supplier list and call order (only while `awaiting_approval`) |
| `POST /orders/{id}/approve?buyer=` | web | Human approval gate: creates call jobs from the approved lists and starts calls |
| `GET /orders/{id}/comparison` | web | Quotes and ranking per material |
| `POST /orders/{id}/selections` | web | Picks → purchase orders + escrow |
| `POST /orders/{id}/status` | web (demo buttons) | `shipped` or `delivered` (releases escrow) |
| `POST /webhooks/mazed` | Mazed | Call result |
| `GET /team/board` | web | Buyers with their orders |
| `GET /overlaps` · `POST /overlaps/{id}/combine` | web | Overlap alerts; combine |
| `GET /notes` · `POST /notes` | web | Shared notes |
| `GET /activity` | web | Activity feed, newest first |

## Team workspace (Imploa requirement)

- **Who works on what:** `/team` page, one column per buyer.
- **Shared resources:** overlap alerts and Combine.
- **Shared knowledge:** quotes are reused across orders; notes feed the ranking.
- **Humans and agents side by side:** every step writes an `activity` row with `actor_type` human or agent.

## Build plan

| Phase | Gate |
| --- | --- |
| 1. Set up: repo, tables, data contracts | G1 formats agreed |
| 2. Build on mocks | G2 mock run end to end |
| 3. Real tools: Grok, Mazed to team phones, Fuji | G3 one real order works |
| 4. Team view polish and demo | G4 demo rehearsed twice |

Tasks per stream: `TASKS.md`.

## Risks and fallbacks

| Risk | Fallback |
| --- | --- |
| Mazed call fails or no answer | Mark `no_answer`, move on; `MOCK_MAZED=true` or recorded results (MAZED-5) |
| Grok returns invalid JSON | JSON mode + one retry with a stricter prompt |
| Search finds no usable suppliers | Demo supplier list; team phones via `ALLOWED_CALL_NUMBERS` |
| Webhook cannot reach the API | Deployed API on Vercel gives a public URL; locally use ngrok |
| Fuji slow or down | `MOCK_CHAIN=true`; status kept in the database |
| Wi-Fi drops on stage | Backup video (DEMO-2) |
