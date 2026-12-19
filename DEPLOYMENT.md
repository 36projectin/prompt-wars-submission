# Deployment

## What is deployed where

| Part | Host | Status |
| --- | --- | --- |
| `frontend/` (Next.js 14) | Vercel, team `36-projects`, project `prompt-wars-submission` | Auto-deploys from GitHub |
| `backend/` (FastAPI + SQLite + SSE + background pipeline) | **Not on Vercel** | Run locally or host on a long-running service |

The backend is not serverless-friendly (local SQLite file, background pipeline, SSE streaming), so Vercel serves the UI only.
Until a backend URL is configured (below), the deployed UI loads but API calls go to `http://localhost:8000` and fail.

## Git-driven deploys

- GitHub repo `36projectin/prompt-wars-submission` is connected to the Vercel project.
- Push to `main` -> Production deploy. Push to any other branch / PR -> Preview deploy.
- Vercel settings: Root Directory `frontend`, Framework Preset Next.js (install/build defaults: `npm install`, `next build`).
- Hobby plan rule: the newest commit must be authored by `36projectin <36project.in@gmail.com>`, otherwise the deploy is Blocked.

## Pointing the UI at a backend

1. Host the backend somewhere reachable over HTTPS.
2. Set its `CORS_ORIGINS` to include the Vercel production URL.
3. Set the frontend env var (it is inlined at build time, so redeploy after changing it):
   ```bash
   vercel env add NEXT_PUBLIC_API_BASE_URL production   # value: https://<backend-host>
   vercel --prod                                        # or push a commit
   ```

## Operating notes for agents

- Use the `vercel` / `gh` wrappers in `~/.local/bin`; in this repo they pick the `36projectin` account from the remote. Do not run `vercel login/logout/switch` or `gh auth switch`. Never print tokens.
- `.vercel/` and `.env.local` are git-ignored; recreate the link with `vercel link --yes --project prompt-wars-submission`.
- Inspect deploys: `vercel ls`, `vercel inspect <url>`, `vercel logs <url>`.
- Local check before pushing: `cd frontend && npm install && npm run build`.
- Never commit `.env` or secrets (`GEMINI_API_KEY` lives only in the backend host's env).
