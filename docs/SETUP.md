# Setup: accounts, keys and deployment

Nothing here is needed to run locally in mock mode. Each section unlocks one real integration.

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

```bash
cp .env.example .env            # leave mocks on to start
cd api && pip install -r requirements.txt && pytest -q && uvicorn app.main:app --reload
cd web && npm install && echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local && npm run dev
```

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

## Turning on real tools (one at a time, after gate G2)

1. Grok: set `XAI_API_KEY`, `MOCK_GROK=false`. Check one order.
2. Mazed: set the `MAZED_*` vars and `ALLOWED_CALL_NUMBERS`, `MOCK_MAZED=false`. Check one call to a team phone.
3. Avalanche: set `AVAX_PRIVATE_KEY`, `ESCROW_CONTRACT_ADDRESS`, `MOCK_CHAIN=false`. Check one transaction on testnet Snowtrace.

If anything breaks on stage, flip that tool's `MOCK_*` back to `true` and redeploy.

## Note on long requests

`POST /orders` runs planning and supplier search inside the request. With real Grok this can take 20–60 s. If Vercel times out, raise the function max duration in the Vercel project settings or split planning into a background job (open task if needed).
