# Year-in-Review Analyst

An honest, evidence-backed annual reflection web app. It ingests a person's year of calendars, journals, expenses, projects, and retros into immutable atomic `Evidence` records, computes every metric and 21-day gap deterministically in Python, synthesizes cross-source insights (including conflicts), verifies every citation, lets users ask follow-up questions and challenge interpretations without mutating evidence, enforces privacy tiers with automated leakage checks before publishing shareable stories, and builds capacity-aware next-year plans.

- **Live Frontend (Vercel)**: https://prompt-wars-submission-eight.vercel.app
- **Live Guided Demo**: https://prompt-wars-submission-eight.vercel.app/demo
- **Backend API (Vercel Python function)**: https://prompt-wars-submission-api.vercel.app
- **Deployment & env var guide**: [DEPLOYMENT.md](DEPLOYMENT.md) | **Agent guide**: [AGENTS.md](AGENTS.md)

## Architecture

```mermaid
flowchart LR
  subgraph Sources["User / Demo Records"]
    ICS[".ics Calendar"]
    CSV[".csv Expenses & Projects"]
    MD[".md Journals & Retros"]
  end

  subgraph Backend["FastAPI Backend (Python 3.11)"]
    P["Parsers"] --> DB[("SQLite (local) / Neon Postgres (prod)\nEvidence, MonthlyMetric, Gap, Insight,\nMetricSource, Override, InsightVersion, Story")]
    M["Deterministic Metrics & Gap Detector"] --> DB
    MS["MetricSource Lineage Builder"] --> DB
    LLM["gemini_json() + Disk Cache\n(backend/llm_cache.json + /tmp)"]
    PR["Privacy Engine\neffective_tier() + Leakage Check"]
    ASK["/api/ask\nBM25 + Support Check"]
    OVR["/api/overrides\nSnapshot + Selective Recompute"]
    PLAN["/api/plan\nCapacity + >25% Risk Flag"]
    STY["/api/story\nTier Filter + 3-Part Scan"]
  end

  subgraph Frontend["Next.js 14 App Router"]
    UI["/ Upload · /dashboard · /timeline\n/plan · /story/[shareId] · /demo"]
  end

  Sources --> P
  DB --> M --> MS
  DB --> ASK --> LLM
  DB --> OVR --> LLM
  DB --> PLAN --> LLM
  DB --> PR --> STY --> LLM
  UI <--> Backend
```

## Evaluator Walkthrough (4 Scenarios)

Try on the **live site first**: https://prompt-wars-submission-eight.vercel.app/demo (or locally at http://localhost:3000/demo).

1. **Multi-source synthesis & hidden conflict (March)** — Click Step 1 to load the synthetic 2026 dataset (*Maya Chen*) and open `/dashboard`. Notice March's **Conflict** card: journal entries call it a "calm month" while `calendar.ics` shows heavy *Atlas Auth v2* meetings. Click **Show evidence** to inspect verified vs. dropped citations, and use **Ask your year** to ask follow-up questions with clickable citation chips.
2. **Thin evidence & unrecorded periods (June)** — Click Step 2 to jump to June (`2026-06`). Zero journal entries were recorded for 33 consecutive days (`2026-05-30` to `2026-07-01`). It renders as a red **Unrecorded period** banner, a shaded Gap band on `/timeline`, a `75%` cell on the **Coverage Meter**, and a **Thin evidence** insight with no fabricated activity.
3. **Challenge & selective recompute (August)** — Click Step 3 to challenge the August insight with *"planned release push, not burnout"*. An immutable `InsightVersion` snapshot is saved first, raw `Evidence` is never modified, only dependent insights (sharing evidence IDs or months) recompute, and an inline **before/after diff** renders with a one-click **Undo**.
4. **Privacy separation (Plan vs. Public Story)** — Click Step 4 to mark `calendar.ics`/`projects.csv`/`retro.md` as **Public** and **October expenses** + **September journal** as **Private**. It generates:
   - a personal **Next-Year Plan** (`/plan`) that *does* incorporate private insights and flags any quarter exceeding historical capacity by >25% as **Over-commitment risk**, and
   - a **Public Story** (`/story/[shareId]`) filtered *before* prompting Gemini and gated by a 3-part leakage check (tier lineage, 5-gram overlap, private amount/email/phone regex), displaying a **Privacy Report**. Changing any tier afterward automatically marks existing stories **stale**.

## Honesty & Privacy Guarantees

- **Immutable raw evidence**: Core fields (`id`, `source_file`, `source_type`, `timestamp`, `locator`, `text`, `structured`) are locked by a SQLAlchemy `before_update` listener. Only `privacy_tier` metadata and one-time journal signal enrichment can update.
- **Zero invented numbers**: All counts, hours, averages, spend totals, variance vs. mean, energy averages, gap durations, and capacity guardrails are computed deterministically in Python.
- **Citation verification & strength in code**: Unknown evidence IDs are dropped; remaining pairs are checked (`supports|partial|no`), and strength is computed deterministically:
  - **Strong**: ≥ 4 verified supporting items **AND** ≥ 2 distinct source types (no gap overlap).
  - **Mixed**: 2–3 items, or ≥ 4 items from 1 source type (no gap overlap).
  - **Thin evidence**: ≤ 1 supporting item, **OR** overlapping a detected `Gap`.
- **Most-restrictive privacy propagation**: `effective_tier(insight)` is the most restrictive of: the insight's own tier, cited `Evidence` tiers, `Evidence` tiers behind cited metrics via `MetricSource`, and active `Override` tiers.
- **Pre-prompt filtering + 3-part leakage check**: Disallowed items are stripped *before* calling Gemini for a story. Before publishing, the generated text and IDs must pass: (a) tier lineage check, (b) 5-gram overlap scan against private evidence text, and (c) regex scan for private currency amounts, emails, and phones. Failures return HTTP `422` and block publishing.
- **Rate-limit-proof demo caching**: `backend/llm_cache.json` stores hashed structured LLM responses (read-only on Vercel with `/tmp` overlay writes), so repeat demos stay fast and work even without `GEMINI_API_KEY`.

## Running Locally (Windows, macOS & Linux)

### 1. Environment variables

Copy `.env.example` to `.env` in the repo root (optional — without `GEMINI_API_KEY`, cached demo prompts still run via `backend/llm_cache.json`):

```bash
# macOS / Linux
cp .env.example .env

# Windows PowerShell
Copy-Item .env.example .env
```

### 2. Backend (FastAPI + Python 3.11)

```bash
cd backend
python3 -m venv .venv        # Windows: py -3.11 -m venv .venv
source .venv/bin/activate    # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

# Run pytest suite (34 tests)
pytest -v

# Start API server on http://localhost:8000
uvicorn app.main:app --reload --port 8000
```

> Production deployments on Vercel install the leaner `backend/requirements.txt` (test dependencies `pytest` and `httpx` are separated into `backend/requirements-dev.txt`).

### 3. Frontend (Next.js 14)

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:3000/demo** (or http://localhost:3000 to upload your own `.ics`, `.csv`, `.md`, `.txt` files).

## API Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Health, DB dialect, Gemini & cache status |
| `GET` | `/api/status` | Loaded dataset counts + latest pipeline run |
| `POST` | `/api/upload` | Multipart upload (`.ics`, `.csv`, `.md`, `.txt`) → runs pipeline synchronously |
| `POST` | `/api/load-demo` | Loads bundled `demo_data/*` → runs pipeline synchronously |
| `GET` | `/api/runs/{run_id}` | Poll pipeline status & progress |
| `GET` | `/api/metrics` | Monthly metrics, summary totals, metric lookup map, and gaps |
| `GET` | `/api/gaps` | Detected 21+ day unrecorded gaps |
| `GET` | `/api/coverage` | Per-month source presence + overall `visible_year_pct` |
| `GET` | `/api/insights` | Verified insights with `effective_tier` (filterable by `type`, `strength`, `month`) |
| `GET` | `/api/insights/{id}` | Insight detail with supporting/dropped `Evidence` items |
| `GET` | `/api/insights/{id}/versions` | `InsightVersion` snapshot history |
| `GET` | `/api/evidence` / `/api/evidence/{id}` | Queryable immutable evidence records |
| `POST` | `/api/ask` | BM25 retrieval + energy/load caveats + verified citations |
| `GET` / `POST` / `DELETE` | `/api/overrides` / `/api/overrides/{id}` | Challenge insight, selectively recompute, diff, and undo |
| `GET` | `/api/privacy/sources` | Source files with tier breakdown |
| `PATCH` | `/api/privacy/source` / `evidence/{id}` / `insight/{id}` | Update privacy tier (supports optional `month`) & mark stories stale |
| `POST` / `GET` | `/api/plan` / `/api/plan/latest` | Capacity-grounded next-year plan with `>25%` over-commitment risk flags |
| `POST` / `GET` | `/api/story` / `/api/stories` / `/api/story/{share_id}` | Tier-filtered shareable story + 3-part leakage check |
