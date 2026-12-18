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
| OPS-1 | Create Supabase project, run `supabase/schema.sql` | Tables visible in Supabase; `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` set in Vercel (api). Until then the live API loses data between serverless instances ("Order not found") | | todo | |
| OPS-2 | Deploy `api/` to Vercel | Live at https://order-orchestration-api-umber.vercel.app (Vercel project `order-orchestration-api`, root `api/`, auto-deploys from `main`). Still needs `store: SupabaseStore` after OPS-1 | Claude | doing | OPS-1 |
| OPS-3 | Deploy `web/` to Vercel | Live at https://order-orchestration-web-amber.vercel.app (project `order-orchestration-web`, root `web/`, `NEXT_PUBLIC_API_URL` set) | Claude | done | |
| OPS-4 | Set `WEB_ORIGIN` on the API to the web URL | Browser calls succeed without CORS errors (currently `*`, works) | | todo | OPS-3 |

## Grok stream

| ID | Task | Acceptance criteria | Owner | Status | Depends on |
| --- | --- | --- | --- | --- | --- |
| GROK-1 | Real planning call | With `MOCK_GROK=false` and `XAI_API_KEY` set, a BMW order returns 2 to 6 sensible materials with canonical names and search briefs | | todo | |
| GROK-2 | Web search for suppliers | Code done (Responses API + `web_search` tool). Check with a live key: real suppliers with source URLs and phone numbers | | todo | GROK-1 |
| GROK-3 | Real ranking | `rank_quotes` returns a ranking with one-line reasons; team notes visibly change the order | | todo | GROK-1 |
| GROK-4 | Combine overlaps | `combine_overlap` asks the best supplier for one quote on the total quantity and stores it | | todo | MAZED-2 |
| GROK-6 | Master briefs + supplier history | Master agent writes a `search_brief` per material; material agents put suppliers from past purchase orders first, then search for new ones; ranking sees the history | Claude | done | |
| GROK-5 | Note extractor (optional) | After each completed call, Grok saves supplier lessons from the transcript as notes | | todo | MAZED-3 |

## Mazed stream

| ID | Task | Acceptance criteria | Owner | Status | Depends on |
| --- | --- | --- | --- | --- | --- |
| MAZED-1 | Set up the Mazed calling agent | Script and answer fields done in code (`mazed.CALL_SCRIPT`, `RESULT_FIELDS`, Claude). Left: create the agent in Mazed with that script, add the extraction fields with the same names, test call to a team phone | | doing | Mazed API docs |
| MAZED-2 | Implement `start_call` | With `MOCK_MAZED=false`, a call job dials an allowed number and passes `call_id` as metadata | | todo | MAZED-1 |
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
