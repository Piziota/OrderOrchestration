# Setup: accounts, keys and deployment

Local development requires a buyer token. Keep all external services mocked initially.

**Keys never go into git, chat or issues.** Put them in a local `.env` (gitignored) and in Vercel environment variables.

## What is needed

| # | What | Where to get it | Env var(s) | Unlocks | Who |
| --- | --- | --- | --- | --- | --- |
| 1 | GitHub repo | github.com/Piziota/OrderOrchestration (public) | – | Code sharing | Piyush |
| 2 | Vercel account linked to GitHub | vercel.com | – | Public URLs for API and web | Piyush |
| 3 | Supabase project (free) | supabase.com → New project → Settings → API | `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | Data that survives restarts; required on Vercel | Ops |
| 4 | xAI API key | console.x.ai | `XAI_API_KEY`, `GROK_MODEL` | Real planning, search, ranking | Grok stream |
| 5 | Mazed API access | Mazed team at the hackathon / Mazed dashboard | `MAZED_API_KEY`, `MAZED_BASE_URL`, `MAZED_AGENT_ID`, `MAZED_WEBHOOK_SECRET` | Real supplier calls | Mazed stream |
| 6 | Team phone numbers | Teammates who role-play suppliers | `ALLOWED_CALL_NUMBERS` | Safe real calls | Mazed stream |
| 7 | Fuji test wallet + test AVAX | New MetaMask wallet + Avalanche Fuji faucet | `AVAX_PRIVATE_KEY` | On-chain orders | Avalanche stream |
| 8 | Deployed escrow contract | `contracts/README.md` | `ESCROW_CONTRACT_ADDRESS` | On-chain orders | Avalanche stream |
| 9 | Imploa workspace | Imploa team at the hackathon | – | Team + coding agents workspace (challenge) | Piyush |

## Local run

From the repository root in PowerShell, with Python 3.11+ and Node installed:

```powershell
Copy-Item .env.example .env -ErrorAction Stop  # first setup only
python -c "import secrets; print(secrets.token_hex(32))"
```

Set `BUYER_TOKENS=buyer-a:<generated value>` in the root `.env`, replacing the entire placeholder. For multiple users, append comma-separated `buyer-id:token` pairs. Use different random values of at least 32 characters per buyer. The seeded IDs are `buyer-a` through `buyer-d`. Restart the API to rotate or revoke tokens.

```powershell
Set-Location api
python -m pip install -r requirements.txt
python -m pytest -q
python -m uvicorn app.main:app --env-file ../.env --reload
```

In another terminal from the repository root, run `cd web`, `npm ci`, then `npm run dev`. Open http://localhost:3000 and paste only the token into the sign-in form. Tokens are held in browser session storage. Use HTTPS outside localhost. This is a shared team demo. Every signed-in buyer can read team data, add notes and run the call queue. Only the assigned buyer may approve, select or confirm shipments for an order.

## Mazed readiness

1. Keep `MOCK_CHAIN=true`. Live settlement is disabled. Start with `MOCK_MAZED=true`. Test approval, quotes and delivery with the mock flow.
2. For persistent deployments apply `supabase/schema.sql` before deploying the API. Existing installations with the original tables can run from the Mazed readiness migration comment. Check for duplicate purchase orders by order and material first. The migration requires uniqueness, restricts direct client access and adds workflow functions for the API service role. Older quotes with unknown provenance cannot be selected.
3. Confirm the request URL, payload fields, metadata echo, terminal events and callback authentication against a real Mazed sample. The current `POST /calls` adapter is provisional. The API requires `X-Webhook-Secret` matching `MAZED_WEBHOOK_SECRET`. If the provider signs callbacks, implement its verification scheme before enabling calls. Never put this secret in the callback URL.
4. Configure HTTPS `MAZED_BASE_URL` and `PUBLIC_API_URL`, the agent ID, API key and a separate random webhook secret. Use only consenting team phones in `ALLOWED_CALL_NUMBERS`. Set `MAX_CALLS_PER_MATERIAL=1` and `MAZED_MAX_CONCURRENT_CALLS=1` for the first trial. Each approved material can still cause a separate call. Avoid switching modes with unfinished jobs.
5. Schedule authenticated `POST /calls/tick` every minute on the deployed API with a buyer bearer token. This also runs every 30 seconds from an open calling page. After three minutes a pending job becomes `no_answer` on the next tick. A timeout does not cancel a provider-side call. A scheduler is required for unattended recovery.
6. Only after verifying the adapter, turn off `MOCK_MAZED` and approve a test plan. Inspect the call details. An invalid callback returns 422 and leaves the job pending for a corrected result or timeout. If no eligible quote comes back, the buyer must follow up manually. Keep supplier outreach disabled.

## Live URLs

- Dashboard: https://order-orchestration-web-amber.vercel.app
- API: https://order-orchestration-api-umber.vercel.app (health: `/health`, docs: `/docs`)

Both Vercel projects (`order-orchestration-web`, `order-orchestration-api`) auto-deploy on every push to `main`.

## Deploy on Vercel (two projects from one repo)

**API**
1. Vercel → Add New → Project → import `Piziota/OrderOrchestration`.
2. Root directory: `api`. Framework preset: FastAPI (or Other). Entry point: `api/index.py`.
3. Environment variables: everything in `.env.example` except `NEXT_PUBLIC_API_URL`. Set `SUPABASE_*` (in-memory storage does not work on serverless). Keep `MOCK_*=true` until each stream turns its integration on.
4. Deploy, then open `https://<api-url>/health`. Set `PUBLIC_API_URL` to that URL (Mazed needs it for the webhook) and redeploy.

**Web**
1. Add another project from the same repo. Root directory: `web`. Framework: Next.js.
2. Environment variable: `NEXT_PUBLIC_API_URL=https://<api-url>`.
3. Deploy. Then set `WEB_ORIGIN=https://<web-url>` on the API project and redeploy the API.

## Long requests

Planning and supplier search run inside order creation. Approval queues calls in the reviewed order. Ensure the hosting request duration accommodates these operations. There is no background retry of interrupted planning or sourcing yet.

## Supplier directory

The procurement API keeps its existing SUPABASE_URL and server key. The directory
has an explicit write destination. Confirm the Supabase project reference first.
Apply supabase/suppliers.sql to the chosen project, independently of schema.sql.
It can be the order project or a separate project. The script creates two
RLS-protected tables, no order-table dependencies and no demo rows.

Configure SUPPLIER_SUPABASE_URL and SUPPLIER_SUPABASE_SERVICE_KEY together on
the API server. Use the URL and service role secret of the same selected
project. Restart and check that GET /health shows supplier_store as SupabaseStore.
Without both variables the directory is memory-only and lost on a cold start.
Setting just one variable fails startup. Never expose the server key to Next.js.

Open Suppliers in the dashboard after creating an order. New Grok searches
populate the directory before approval. Existing order snapshots remain
unchanged. No historical phone numbers are imported from call jobs or quotes,
because team numbers can appear there. Verify the company identity, source,
specification and delivery details during approval. A phone match establishes
only that the cited page contains the proposed number. Failed checks, redirects,
non-HTML pages and local-only phone formats require manual review.

Run python benchmark_suppliers.py from api with the environment loaded.
Default mocks test the 20 cases offline. With MOCK_GROK=false and XAI_API_KEY
set, the script requests 20 live searches plus any parsing retries, which may
incur charges. Review product URLs manually for relevance. Record how often at
least five independent relevant suppliers have matching contact numbers before
deciding whether to supplement Grok with Apify. No calls or database writes
are made by this benchmark.
