# DataPulse

> **Compare dataset versions. Understand what changed. Trace the impact on the code that uses them.**

DataPulse is a public, no-login MVP for comparing two CSV dataset versions. It reports schema, data-quality, and distribution changes; calculates a transparent health score; and can statically inspect an optional Python script or Jupyter notebook for references to affected columns.

## What it does

- **Compares schemas:** reports added, removed, renamed (heuristically matched), and type-changed columns.
- **Checks data quality:** compares missing values, duplicate rows, and row counts.
- **Detects distribution drift:** analyzes numeric and categorical columns, with safeguards for identifier-like high-uniqueness columns.
- **Explains the health score:** shows the findings, severity/category deductions, and scoring rules used by the engine.
- **Traces code impact:** finds supported column references in `.py` and `.ipynb` source and attaches source locations to matching findings.
- **Explains findings:** uses deterministic local explanations by default; optional Gemini explanations can be enabled on the backend.
- **Exports reports:** downloads the report returned by the API as JSON or Markdown.

The score starts at 100. The current engine applies weights of 15/5/1 points for Critical/Warning/Informational findings, with per-severity deduction caps of 100/35/10. These are engine rules, not user-configurable settings.

## Technology

- **Frontend:** Next.js App Router, React, TypeScript, and Tailwind CSS.
- **API:** Python FastAPI.
- **Analysis engine:** pandas, NumPy, SciPy, and Python's standard-library AST tools.
- **Optional explanations:** Gemini through a backend REST request.
- **Validation:** pytest and Ruff for Python; Vitest, ESLint, and the Next.js production build for the frontend.

## Architecture

The browser sends multipart uploads directly to FastAPI. The API delegates analysis to `api/analysis.py`, which calls the existing `datapulse/` engine, creates a structured JSON report and a Markdown rendering, and returns both to the frontend. The frontend displays only the API response and builds its downloads from that response.

```text
Browser (Next.js)
  └─ multipart POST /api/v1/analyze
       └─ FastAPI upload validation and size limits
            └─ api/analysis.py
                 ├─ datapulse.loader / profiler
                 ├─ schema_diff / quality / drift
                 ├─ optional impact tracing (AST)
                 ├─ explanations (local fallback / optional Gemini)
                 ├─ health scoring
                 └─ JSON report + Markdown report
```

See [Architecture](docs/ARCHITECTURE.md), [API](docs/API.md), [Environment](docs/ENVIRONMENT.md), and [Security](docs/SECURITY.md) for details.

## Project structure

```text
api/
  main.py                 FastAPI endpoints, CORS, upload validation and limits
  analysis.py             End-to-end analysis orchestration
datapulse/
  loader.py               CSV/code loading and validation
  profiler.py             Dataset and column profiles
  schema_diff.py          Schema changes
  quality.py              Data-quality comparisons
  drift.py                Numeric and categorical distribution drift
  impact.py               Static Python AST column-reference analysis
  scoring.py              Health score and transparent deductions
  explain.py              Deterministic and optional Gemini explanations
  report.py               JSON and Markdown reports
  models.py               Finding and code-reference models
frontend/
  src/app/                Next.js App Router pages and theme styles
  src/components/         Dashboard and analysis UI
  src/lib/                API client, response types and formatting
sample_data/              Example datasets and consumer script
tests/                    Python test suite
frontend/tests/           Frontend component and API-client tests
docs/                     Architecture, API, environment and security docs
render.yaml               Legacy Render Blueprint (not used by the Vercel projects)
.python-version           Python 3.12 runtime for the Vercel backend
pyproject.toml            Ruff/pytest config and explicit Vercel app entrypoint
requirements-prototype.txt Optional dependencies for the old Streamlit scaffold
```

The root `app.py` is a scaffold from the earlier Streamlit prototype; it is **not** the current web application's entry point. Use the FastAPI and Next.js commands below. Streamlit and Plotly are isolated in the optional `requirements-prototype.txt`, not installed by the API runtime requirements.

## Prerequisites

- Python 3.12 for the Vercel backend (the version used in CI).
- Node.js 22 and npm for the frontend CI/build.
- Git.

## Install

```powershell
git clone https://github.com/NoorFatima-avyn/DataPulse.git
Set-Location DataPulse
python -m venv .venv
```

Activate the virtual environment, then install the repository's Python and development requirements:

```powershell
# Windows PowerShell
.venv\Scripts\Activate.ps1

# macOS/Linux (run instead of the Windows command)
# source .venv/bin/activate

python -m pip install -r requirements-dev.txt
```

Create the backend environment file:

```powershell
Copy-Item .env.example .env
```

On macOS/Linux, use `cp .env.example .env`. Keep real keys in the ignored `.env` file; see [Environment configuration](docs/ENVIRONMENT.md).

## Run locally

Start the backend from the repository root:

```powershell
uvicorn api.main:app --reload --env-file .env
```

The API listens at `http://127.0.0.1:8000`. In another terminal, install and start the frontend:

```powershell
Set-Location frontend
npm ci
Copy-Item .env.example .env.local
npm run dev
```

On macOS/Linux, use `cp .env.example .env.local` instead of `Copy-Item`. Open `http://localhost:3000`. The frontend environment file points the browser to the backend at `http://localhost:8000`; the backend's default CORS origin is `http://localhost:3000`.

For API details and a direct upload example, see [API documentation](docs/API.md).

## Use the application

1. Select the older and newer CSV files.
2. Optionally select a Python `.py` script or Jupyter `.ipynb` notebook that uses the data.
3. Run the analysis and review the score, comparison, findings, explanations, recommended actions, and code references.
4. Download the JSON or Markdown report.

The repository includes `sample_data/customers_v1.csv`, `sample_data/customers_v2.csv`, and `sample_data/train.py` for a local demonstration.

## Supported files and resource limits

- Dataset uploads must have a `.csv` filename and valid UTF-8/UTF-8-SIG CSV content.
- Optional code uploads must have a `.py` or `.ipynb` filename.
- CSV files support up to 500 columns.
- The default maximum multipart request is **4 MiB**, including multipart overhead and all files, to stay below Vercel's 4.5 MB default function request-body limit.
- Vercel's public-beta **20 MiB** request-body option is opt-in and plan-dependent. It requires `VERCEL_SUPPORT_LARGE_REQUEST_BODY=1` and 4 GB Performance memory; only then set `DATAPULSE_MAX_UPLOAD_BYTES=20971520`.
- Each CSV is limited by default to 100,000 data rows and 500,000 data cells (`rows × columns`). These are configurable backend limits.
- The API accepts 30 analysis attempts per 60 seconds per process and processes one upload/analysis at a time per process by default. Excess requests may receive HTTP 429; a busy process responds with HTTP 503. Vercel instances do not share these in-memory counters or slots, so these are not deployment-wide limits.
- Uploads must complete within 120 seconds by default. This is a body-receive timeout; it is not a hard CPU timeout for synchronous analysis.

Callers served by the same process share its in-memory rate budget: the public MVP has **no login, account-level quotas, or per-user limits**. Vercel instances do not share counters; they reset when a process is recycled. See [API documentation](docs/API.md) and [Environment configuration](docs/ENVIRONMENT.md) for the exact settings and ranges.

## Deploy

Create two Vercel projects connected to the same GitHub repository.

### Project 1 — Frontend

- **Git Repository:** `NoorFatima-avyn/DataPulse`
- **Production Branch:** `phase-2-web-app`
- **Root Directory:** `frontend`
- **Framework Preset:** Next.js
- **Node.js Version:** 22
- **Install Command:** `npm ci`
- **Build Command:** `npm run build`
- **Output Directory:** default/blank
- **Environment Variable:** `NEXT_PUBLIC_DATAPULSE_API_URL` = actual backend project's HTTPS origin. Set it in the environments where the frontend is built.

### Project 2 — Backend

- **Git Repository:** `NoorFatima-avyn/DataPulse`
- **Production Branch:** `phase-2-web-app`
- **Root Directory:** repository root (`.`)
- **Framework Preset:** FastAPI
- **Python Version:** 3.12 from `.python-version`
- **Install Command:** default (Vercel installs from root `requirements.txt`)
- **Build Command:** default/blank
- **Environment Variable:** `DATAPULSE_CORS_ORIGINS` = actual frontend HTTPS origin(s) for the applicable deployment environment. Set the Production value after the frontend is deployed; this is required at Vercel startup.
- **Environment Variable:** `DATAPULSE_MAX_UPLOAD_BYTES=4194304` for the standard Vercel body limit. Leave `VERCEL_SUPPORT_LARGE_REQUEST_BODY` unset unless deliberately enabling the beta.

The backend entrypoint is pinned as `api.main:app` in `pyproject.toml`; its imports resolve the existing `api/` and `datapulse/` packages from the repository root. Deploy the frontend once to obtain its actual origin, configure that origin for backend CORS, deploy the backend, then set the backend's actual HTTPS origin in the frontend variable and redeploy.

Do not set `GEMINI_API_KEY` in the frontend project or in any `NEXT_PUBLIC_*` variable. To enable Gemini, add it as a protected backend environment variable only. See [Environment configuration](docs/ENVIRONMENT.md) for all settings, including the optional Vercel upload beta.

## Testing and linting

Run Python checks from the repository root:

```powershell
python -m pytest -v
ruff check .
```

Run frontend checks from `frontend/`:

```powershell
npm test
npm run lint
npm run build
```

## Security and privacy

- Uploaded Python and notebook code is parsed for column references; it is never executed.
- The API processes data for the current request and closes its temporary upload streams after analysis. Responses are marked `Cache-Control: no-store`; the application does not provide persistent dataset storage.
- Gemini is optional. When configured, the backend sends only allow-listed finding metadata (category, severity, and a coarse issue type), not dataset values, column names, or uploaded code.
- `GEMINI_API_KEY` is a backend secret. `NEXT_PUBLIC_DATAPULSE_API_URL` is intentionally public and must not contain credentials.
- The API is intentionally public without login. Rate and concurrency controls are process-local, not global or per-user; limits are not shared across Vercel instances.
- Upload and data-shape limits, concurrency, and upload timeout bound normal work, but do not provide a hard CPU kill or guaranteed fairness against abuse. Keep the configured limits conservative and monitor service resource use.

Read [Security](docs/SECURITY.md) before deploying.

## Current limitations

- Dataset input is CSV only; there is no Excel/Parquet import or analysis history.
- Rename matching and AST-based code-reference detection are heuristic/static analyses, not full semantic analysis or program execution.
- Gemini requires an external key and network access; deterministic explanations are used when it is unavailable.
- There are no accounts, authentication, account-level quotas, persistence, or analysis history. Rate limits are in-memory and instance-local.
- The API has no queue, no hard deadline for synchronous analysis, and no guaranteed fairness between anonymous callers.

## License

DataPulse is licensed under the MIT License; see [LICENSE](LICENSE).
