# Agent guide

- Layout:
  - `frontend/` — Next.js 14 App Router UI (Vercel project `prompt-wars-submission`, root dir `frontend`, https://prompt-wars-submission-eight.vercel.app).
  - `backend/` — FastAPI + SQLModel API (Vercel Python function project `prompt-wars-submission-api`, root dir `backend`, https://prompt-wars-submission-api.vercel.app).
  - `demo_data/` (mirrored to `backend/demo_data/` for Vercel root-dir bundling) — synthetic 2026 dataset.
  - `backend/llm_cache.json` — committed disk cache for fast, rate-limit-proof demo runs (read-only on Vercel; new misses write to `/tmp`).
- Deployment, Neon Postgres, env vars, and troubleshooting: see [DEPLOYMENT.md](DEPLOYMENT.md). Pushing to `main` deploys production.
- Account & security rules (strict):
  - Never run `vercel login/logout/switch` or `gh auth switch`.
  - Never print, log, or commit tokens or secrets (`.env` stays local and untracked).
  - All commits must be authored by `36projectin <36project.in@gmail.com>` (Vercel Hobby requirement).
  - Push over HTTPS only.
- Run `cd frontend && npm run build` and `pytest` inside `backend/` before pushing changes.
- App behavior and API reference: [README.md](README.md).
