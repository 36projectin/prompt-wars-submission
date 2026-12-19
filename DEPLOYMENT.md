# Deployment

## Two-project Vercel architecture

Both projects belong to Vercel team `36-projects` (Hobby), are connected to GitHub repo `36projectin/prompt-wars-submission`, and auto-deploy on pushes to `main` (preview deploys for other branches / PRs).

| Project name | Root Directory | Framework / Runtime | Production URL |
| --- | --- | --- | --- |
| `prompt-wars-submission` | `frontend` | Next.js 14 (App Router) | https://prompt-wars-submission-eight.vercel.app |
| `prompt-wars-submission-api` | `backend` | Python 3.12 FastAPI (`api/index.py`) | https://prompt-wars-submission-api.vercel.app |

## Database (Serverless Postgres via Neon)

- Local development defaults to SQLite (`backend/year_in_review.db`).
- On Vercel, SQLite does not persist across invocations. Provision **Neon Postgres** from the Vercel Marketplace and attach it to `prompt-wars-submission-api` so `DATABASE_URL` / `POSTGRES_URL` is injected automatically.
- `backend/app/config.py` normalizes `postgres://` and `postgresql://` URLs to `postgresql+psycopg://` (using `psycopg[binary]`).
- `backend/app/db.py` creates all tables idempotently (`models.py` + `contracts.py`: `Evidence`, `MonthlyMetric`, `Gap`, `Insight`, `InsightEvidenceLink`, `PipelineRun`, `Override`, `InsightVersion`, `MetricSource`, `Story`) via `ensure_db_initialized()` so cold starts never fail even if ASGI lifespan is skipped.

## Environment variables

| Name | Project | Required? | Example / Value | Where set |
| --- | --- | --- | --- | --- |
| `NEXT_PUBLIC_API_BASE_URL` | Frontend | Yes | `https://prompt-wars-submission-api.vercel.app` | Vercel Env (Production + Preview). **Inlined at build time — redeploy after changing.** |
| `DATABASE_URL` (or `POSTGRES_URL`) | Backend | Yes (prod) | `postgresql://...sslmode=require` | Injected by Neon integration (Production + Preview) |
| `CORS_ORIGINS` | Backend | Yes | `https://prompt-wars-submission-eight.vercel.app` | Vercel Env (Production + Preview) |
| `CORS_ORIGIN_REGEX` | Backend | Optional | `https://.*\.vercel\.app` | Defaulted in code; allows preview deployments |
| `DEMO_DATA_DIR` | Backend | Optional | `demo_data` | Bundled at `backend/demo_data` via `vercel.json` `includeFiles` |
| `GEMINI_MODEL` | Backend | Optional | `gemini-3.5-flash-lite` | Defaulted in code |
| `GEMINI_API_KEY` | Backend | Optional* | *(secret)* | `vercel env add GEMINI_API_KEY production` inside `backend/` |

\*When `GEMINI_API_KEY` is omitted, the app serves all demo flows from the committed `backend/llm_cache.json`. Uncached live prompts return a friendly HTTP 503 message (`gemini_not_configured`).

## Serverless adaptations

- **LLM cache on read-only filesystem**: `backend/app/llm.py` reads `backend/llm_cache.json` (committed, read-only on Vercel) merged with `/tmp/year_in_review_llm_cache.json` (writable overlay). New entries write to `/tmp` on Vercel and to `backend/llm_cache.json` locally.
- **No background tasks after response**: `POST /api/load-demo`, `POST /api/upload`, `POST /api/overrides`, and `POST /api/story` run synchronously within the request before returning so serverless invocations never get frozen mid-work. `GET /api/runs/{id}` still reports run status.
- **SSE -> Polling**: `UploadClient.tsx` polls `GET /api/runs/{id}` every 1.5s instead of opening an `EventSource` stream.
- **Bundling**: `backend/vercel.json` uses `includeFiles: "{demo_data/**,llm_cache.json,app/**}"`, `maxDuration: 60`, and rewrites `/(.*)` to `/api/index.py`. Dev/test packages (`pytest`, `httpx`) live in `backend/requirements-dev.txt` to keep the production bundle lean.

## Creating / linking the backend project (one-time)

If setting up `prompt-wars-submission-api` from the Vercel CLI on a machine with the `36projectin` account wrapper:

```bash
vercel project add prompt-wars-submission-api
cd backend
vercel link --yes --project prompt-wars-submission-api
# Set Root Directory to "backend" in Vercel Project Settings -> General (or via PATCH /v9/projects/{id})
vercel git connect https://github.com/36projectin/prompt-wars-submission.git
vercel env add CORS_ORIGINS production          # https://prompt-wars-submission-eight.vercel.app
vercel env add GEMINI_API_KEY production        # optional
# Attach Neon Postgres via Vercel Marketplace -> Storage -> Create Neon DB -> Connect to prompt-wars-submission-api
```

Then point the frontend at the backend and **redeploy** (because `NEXT_PUBLIC_API_BASE_URL` is inlined at build time):

```bash
cd frontend
vercel link --yes --project prompt-wars-submission
vercel env add NEXT_PUBLIC_API_BASE_URL production   # https://prompt-wars-submission-api.vercel.app
vercel env add NEXT_PUBLIC_API_BASE_URL preview      # https://prompt-wars-submission-api.vercel.app
vercel --prod
```

## Troubleshooting

- **Blocked deploy on Vercel Hobby**: newest commit author must be `36projectin <36project.in@gmail.com>`.
- **CORS error in browser**: verify `CORS_ORIGINS` includes `https://prompt-wars-submission-eight.vercel.app` (and `CORS_ORIGIN_REGEX` allows preview domains).
- **500 on cold start / missing tables**: verify `DATABASE_URL` or `POSTGRES_URL` is set on `prompt-wars-submission-api` and points to Neon Postgres (not SQLite).
- **Function timeout on `/api/load-demo`**: ensure `backend/llm_cache.json` is committed and included in `backend/vercel.json` `includeFiles` so cached demo runs complete in ~1–2s without live Gemini calls.
- **UI still hitting `localhost:8000`**: `NEXT_PUBLIC_API_BASE_URL` was set without triggering a fresh frontend build/redeploy.

## Notes from first production deploy

- `prompt-wars-submission.vercel.app` belongs to another Vercel account (the name is global). This project's frontend alias is `prompt-wars-submission-eight.vercel.app`; always verify the page `<title>` (should be "Year-in-Review Analyst"), not just the HTTP status.
- Backend runtime is Python 3.12 (`backend/.python-version`); 3.11 conflicts with Vercel's generated uv project (`requires-python ==3.12.*`).
- Neon resource `year-in-review-db` is attached to `prompt-wars-submission-api` (Production, Preview, Development).
- `GEMINI_API_KEY` is not set by default: demo flows replay from `backend/llm_cache.json`. To enable live Gemini: `cd backend && vercel env add GEMINI_API_KEY production`, then redeploy the backend.
- CLI deploys from `backend/` fail (Root Directory is already `backend`); deploy it from the repo root with `VERCEL_ORG_ID`/`VERCEL_PROJECT_ID` taken from `backend/.vercel/project.json`, or just push to `main`.
