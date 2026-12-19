# Year-in-Review Analyst (Phase 1)

An honest, evidence-backed annual reflection web app. It ingests a person's year of calendars, journals, expenses, projects, and retros into immutable atomic `Evidence` records, computes all metrics and gap detection deterministically in Python, labels journal mood/themes per month with Gemini, synthesizes cross-source insights (including conflicts), and verifies every citation in a second Gemini pass before assigning evidence strength in code.

> Deployment: the frontend auto-deploys to Vercel on every push to `main`; see [DEPLOYMENT.md](DEPLOYMENT.md). Agents: see [AGENTS.md](AGENTS.md).

## Stack

- **Backend**: FastAPI (Python 3.11), SQLite via SQLModel, `google-genai` SDK
- **Frontend**: Next.js 14 (App Router, TypeScript, Tailwind CSS)
- **Demo Data**: Synthetic 2026 dataset for fictional engineer *Maya Chen* in `/demo_data`

## Repository Layout

```text
.
├── .env.example
├── demo_data/                # Generated synthetic 2026 dataset
│   ├── calendar.ics          # ~1,500 expanded events (RRULE recurring + ad-hoc)
│   ├── journal.md            # Dated entries; blank June gap; Mar "calm month" conflict
│   ├── expenses.csv          # Oct spending spike
│   ├── projects.csv          # Project starts & finishes
│   └── retro.md              # 4 quarterly retro notes
├── backend/
│   ├── app/                  # FastAPI, parsers, deterministic metrics, Gemini pipeline
│   ├── scripts/
│   │   └── generate_demo_data.py
│   ├── tests/                # pytest suite (parsers, metrics, gaps, verification)
│   └── requirements.txt
└── frontend/                 # Next.js 14 App Router UI (/ and /dashboard)
```

## Setup

### 1. Environment variables

Copy `.env.example` to `.env` in the repo root and set your Gemini key:

```powershell
Copy-Item .env.example .env
```

```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
```

> Without `GEMINI_API_KEY`, ingestion, deterministic metrics, and 21-day gap detection still run honestly, and the UI surfaces a clear notice that LLM journal labeling, synthesis, and verification were skipped.

### 2. Backend (FastAPI + Python 3.11)

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Optional: regenerate /demo_data deterministically
python scripts\generate_demo_data.py

# Run pytest suite
pytest

# Start API server on http://localhost:8000
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend (Next.js 14)

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open **http://localhost:3000** and click **Load demo year** (or upload your own `.ics`, `.csv`, `.md`, `.txt` files).

## API Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Health + Gemini config status |
| `GET` | `/api/status` | Loaded dataset counts + latest pipeline run |
| `POST` | `/api/upload` | Multipart upload (`.ics`, `.csv`, `.md`, `.txt`) → starts pipeline |
| `POST` | `/api/load-demo` | Loads `/demo_data/*` → starts pipeline |
| `GET` | `/api/runs/{run_id}` | Poll pipeline status & progress |
| `GET` | `/api/runs/{run_id}/stream` | Server-Sent Events (SSE) live pipeline progress |
| `GET` | `/api/metrics` | Monthly metrics, summary totals, metric lookup map, and gaps |
| `GET` | `/api/gaps` | Detected 21+ day unrecorded gaps |
| `GET` | `/api/insights` | Verified insights (filterable by `type`, `strength`, `month`) |
| `GET` | `/api/insights/{id}` | Insight detail with full supporting/dropped `Evidence` items |
| `GET` | `/api/evidence` | Queryable immutable evidence records |

## Evidence Strength Rules (Computed in Code)

- **Strong**: ≥ 4 verified supporting items **AND** ≥ 2 distinct source types (and no gap overlap).
- **Mixed**: 2–3 supporting items, or ≥ 4 items from a single source type (and no gap overlap).
- **Thin evidence**: ≤ 1 supporting item, **OR** the insight's months overlap a detected `Gap`. Thin insights carry an explicit disclaimer and are never presented as fact.

## Built-in Demo Dataset Acceptance Signals

- **August 2026 release push**: Heavy meeting count/hours + late-evening (after 8pm) & weekend work sessions around *CareSync v3.0* GA.
- **March 2026 hidden conflict**: Journal entries repeatedly describe March as a "calm month" while `calendar.ics` is packed with *Atlas Auth v2* migration meetings.
- **June 2026 unrecorded gap**: Zero journal entries for the entire month of June (33 consecutive days from `2026-05-30` to `2026-07-01`), surfaced as a red **Unrecorded period** banner with zero invented June activity.
- **October 2026 spending spike**: Post-launch travel, home office upgrades, and recovery spend far above the yearly monthly mean.
