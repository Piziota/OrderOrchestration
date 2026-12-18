# TASKS

Status: `todo` · `doing` · `done` · `blocked`. Claim a task by setting owner and status in your first commit (see `AGENTS.md`).
Phases and gates: `docs/SYSTEM_DESIGN.md`, "Build plan". Do not start phase 3 tasks before gate G2 passes.

## Gates

| Gate | Passes when | Status |
| --- | --- | --- |
| G1 Formats agreed | `api/app/models.py` and `docs/DATA_CONTRACTS.md` reviewed by all streams | done |
| G2 Mock run end to end | `pytest -q` green and the web flow works order → paid with all mocks on | done (backend), check web (WEB-1) |
| G3 One real order works | One order runs with real Grok, a real Mazed call to a team phone, and a Fuji transaction | todo |
| G4 Demo rehearsed twice | `docs/DEMO.md` run twice without fixes, backup video recorded | todo |

## Ops (setup and deployment)

| ID | Task | Acceptance criteria | Owner | Status | Depends on |
| --- | --- | --- | --- | --- | --- |
| OPS-1 | Create Supabase project, run `supabase/schema.sql` | Done: Supabase `supabase-aqua-xylophone` via the Vercel integration (sets `SUPABASE_URL`, `SUPABASE_SECRET_KEY` on the API project); schema run with RLS on | Claude | done | |
| OPS-2 | Deploy `api/` to Vercel | Live at https://order-orchestration-api-umber.vercel.app (Vercel project `order-orchestration-api`, root `api/`, auto-deploys from `main`). Still needs `store: SupabaseStore` after OPS-1 | Claude | doing | OPS-1 |
| OPS-3 | Deploy `web/` to Vercel | Live at https://order-orchestration-web-amber.vercel.app (project `order-orchestration-web`, root `web/`, `NEXT_PUBLIC_API_URL` set) | Claude | done | |
| OPS-4 | Set `WEB_ORIGIN` on the API to the web URL | Browser calls succeed without CORS errors (currently `*`, works) | | todo | OPS-3 |

## Grok stream

| ID | Task | Acceptance criteria | Owner | Status | Depends on |
| --- | --- | --- | --- | --- | --- |
| GROK-DIRECTORY | Supplier directory | Local directory, phone checks and benchmark harness tested. Live tables created. Live Grok benchmark pending | Codex | doing | |
| GROK-1 | Real planning call | With `MOCK_GROK=false` and `XAI_API_KEY` set, a BMW order returns 2 to 6 sensible materials with canonical names and search briefs. Verified live: steel sheet + quench-and-temper + zinc plating, ~55 s | Claude | done | |
| GROK-2 | Web search for suppliers | Code done (Responses API + `web_search` tool). Verified live 18 Dec: 25 real suppliers for the BMW bracket, all with phone and source URL | Claude | done | GROK-1 |
| GROK-3 | Real ranking | `rank_quotes` returns a ranking with one-line reasons; team notes visibly change the order | | todo | GROK-1 |
| GROK-4 | Combine overlaps | `combine_overlap` asks the best supplier for one quote on the total quantity and stores it | | todo | MAZED-2 |
| GROK-6 | Master briefs + supplier history | Master agent writes a `search_brief` per material; material agents put suppliers from past purchase orders first, then search for new ones; ranking sees the history | Claude | done | |
| GROK-5 | Note extractor (optional) | After each completed call, Grok saves supplier lessons from the transcript as notes | | todo | MAZED-3 |

## Approval gate (new flow, see AGENTS.md)

| ID | Task | Acceptance criteria | Owner | Status | Depends on |
| --- | --- | --- | --- | --- | --- |
| APPROVAL-1 | Backend: stop before calling | After material agents finish, order status is `awaiting_approval` and no call job exists yet. `GET /orders/{id}/plan` returns per material: spec, search brief, supplier list (name, phone, location, source URL, previous orders). `PUT /orders/{id}/plan` saves buyer edits (spec, remove/add/reorder suppliers). `POST /orders/{id}/approve?buyer=` creates call jobs from the approved list in that order, logs a human activity row, sets `calling`. Calling before approval returns 409. Tests cover: no calls before approval, edits change the call jobs, approval starts calls | Claude | done | |
| APPROVAL-2 | Web: approval screen | Order page in `awaiting_approval` shows each material with editable spec, the supplier list (phone, source link, "ordered before" badge), remove / add / move up-down, and one "Approve and start calls" button | Claude | done | APPROVAL-1 |
| APPROVAL-3 | Phone numbers from Grok | `find_suppliers` returns the phone number from the supplier's own site for every supplier; suppliers without a number are flagged in the approval screen | Claude | done | GROK-2 |

## Mazed stream

| ID | Task | Acceptance criteria | Owner | Status | Depends on |
| --- | --- | --- | --- | --- | --- |
| MAZED-1 | Set up the Mazed calling agent | Script and answer fields done in code (`mazed.CALL_SCRIPT`, `RESULT_FIELDS`, Claude). Left: create the agent in Mazed with that script, add the extraction fields with the same names, test call to a team phone | | doing | Mazed API docs |
| MAZED-2 | Implement `start_call` | With `MOCK_MAZED=false`, a call job dials an allowed number and passes `call_id` as metadata; calls run one by one (`MAZED_MAX_CONCURRENT_CALLS=1`) | | todo | MAZED-1, Mazed API docs |
| MAZED-3 | Implement `parse_webhook` | A real Mazed webhook payload becomes a `CallResult`; quote appears in the comparison | | todo | MAZED-2, OPS-2 |
| MAZED-4 | Timeouts | Calls still `pending` after 3 minutes become `no_answer`, and the order moves on to compare | Codex | done | MAZED-2 |
| MAZED-5 | Recorded backup results | A switch that replays saved real results if live calls fail on stage | | todo | MAZED-3 |

## Avalanche stream

| ID | Task | Acceptance criteria | Owner | Status | Depends on |
| --- | --- | --- | --- | --- | --- |
| AVA-1 | Test wallet and test AVAX | New wallet funded from the Fuji faucet; key stored only in Vercel env | | todo | |
| AVA-2 | Deploy `OrderEscrow.sol` to Fuji | Contract address in `ESCROW_CONTRACT_ADDRESS`; visible on testnet Snowtrace | | todo | AVA-1 |
| AVA-3 | Implement `avalanche.py` with web3.py | `create_order` locks a symbolic amount and returns tx hash + chain id; `update_status` calls `markShipped` / `confirmDelivery` | | todo | AVA-2 |
| AVA-4 | Explorer links | Dashboard shows working Snowtrace links for every purchase order | | todo | AVA-3 |

## Web stream

| ID | Task | Acceptance criteria | Owner | Status | Depends on |
| --- | --- | --- | --- | --- | --- |
| WEB-1 | Click through the mock flow | Create order → comparison → pick → shipped → delivered → paid works in the browser against local API | | todo | |
| WEB-2 | Supabase realtime | Team page and activity feed update through Supabase realtime instead of polling | | todo | OPS-1 |
| WEB-3 | Call progress view | Order page shows each call (supplier, status) while status is `calling` | | todo | |
| WEB-4 | Demo polish | Readable on a projector; empty and error states for every section | | todo | WEB-1 |

## Demo

| ID | Task | Acceptance criteria | Owner | Status | Depends on |
| --- | --- | --- | --- | --- | --- |
| DEMO-1 | Rehearse `docs/DEMO.md` | Two clean runs on the deployed app | | todo | G3 |
| DEMO-2 | Backup video | Screen recording of one full run saved and shared with the team | | todo | DEMO-1 |


## Club orders

| ID | Task | Acceptance criteria | Owner | Status | Depends on |
| --- | --- | --- | --- | --- | --- |
| CLUB-1 | Club orders view | `/shipping` page shows who orders what from which supplier; 2+ orders at one supplier can be clubbed into one parcel (`GET /shipping`, `POST /shipments`), logged in activity; test passes | Claude | done | APPROVAL-1 |
| CLUB-2 | One quote for a clubbed parcel | Mazed asks the supplier for one price and one delivery for the combined quantity | | todo | CLUB-1 |
