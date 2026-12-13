# DataPulse architecture

DataPulse consists of a Next.js browser application, a FastAPI upload/report API, and the existing Python analysis engine. The frontend calls FastAPI directly; Next.js does not proxy uploads through an application route.

## Components

### Next.js frontend

`frontend/src/app/` contains the App Router page and shared styles. `frontend/src/components/` contains the dashboard, upload panel, score and finding views, comparison UI, and report download controls. `frontend/src/lib/api-client.ts` submits a `FormData` request to the configured API URL and validates the response against the TypeScript report types.

The browser renders the returned report and creates JSON/Markdown downloads from that response. It does not create fallback analysis metrics.

### FastAPI layer

`api/main.py` defines:

- `GET /api/v1/healthz` for a simple health check.
- `POST /api/v1/analyze` for the two CSV files and optional code file.

The API validates filename extensions and upload sizes, applies configured CORS, passes seekable uploads to the analysis function, maps loader errors to client responses, and closes uploaded temporary streams after the request. The API returns a JSON object containing the structured report and its Markdown rendering.

`api/analysis.py` is the orchestration layer. It loads the datasets, creates profiles, runs the finding engines, optionally traces uploaded code, adds explanations, calculates health, and builds both report forms. It contains orchestration only; the engine logic remains in `datapulse/`.

### `datapulse/` analysis engine

| Module | Responsibility |
|---|---|
| `models.py` | Shared `Finding`, severity, and code-reference models. |
| `loader.py` | Reads and validates UTF-8/UTF-8-SIG CSV, `.py`, and `.ipynb` uploads. Notebook code cells are extracted without running them. |
| `profiler.py` | Builds dataset and per-column profiles, including counts, missingness, duplicates, and numeric/categorical summaries. |
| `schema_diff.py` | Detects added, removed, renamed (heuristically matched), and type-changed columns. |
| `quality.py` | Compares missing-value, duplicate-row, and row-count quality signals. |
| `drift.py` | Detects numeric and categorical distribution changes, including PSI-based checks and safeguards for identifier-like columns. |
| `impact.py` | Parses source with Python's `ast` module and attaches matching column references and locations to findings. |
| `explain.py` | Adds deterministic explanations and actions; optionally requests concise explanations from Gemini using coarse, allow-listed finding metadata. |
| `scoring.py` | Deduplicates findings and computes the health score, deductions, scoring rules, status, and contributing findings. |
| `report.py` | Serializes the report to JSON-compatible data and renders Markdown. |

## Analysis and report flow

1. The browser sends `old_csv`, `new_csv`, and optionally `code_file` as multipart form fields.
2. FastAPI checks request size and filename extensions, then passes the file streams to `api.analysis.analyze_datasets`.
3. `loader.py` validates and loads the CSVs. `profiler.py` computes their profiles.
4. `schema_diff.compare_schema`, `quality.compare_quality`, and `drift.detect_drift` generate findings.
5. If code was supplied, `loader.py` extracts Python source and `impact.trace_impact` uses AST analysis to attach references. Uploaded code is not executed.
6. `explain.explain` supplies deterministic plain-language content and may replace explanations using Gemini if configured and reachable. Recommended actions remain generated locally.
7. `scoring.evaluate_health` calculates the score from the resulting findings.
8. `report.build_report` assembles metadata, profiles, findings, health details, and code impact. `report.generate_markdown_report` renders the same report as Markdown.
9. FastAPI returns `{ "report": ..., "markdown_report": ... }`; the frontend displays and exports those response values.

## Finding and scoring contracts

A `Finding` records its category, severity, optional affected column, title, technical detail, old/new values, explanations, recommended action, and code references. The report groups findings into `schema`, `quality`, `drift`, and `other`.

The current scoring engine starts at 100 and applies weights of 15, 5, and 1 for Critical, Warning, and Informational findings. Per-severity deduction caps are 100, 35, and 10; the final score is clamped from 0 to 100. Status bands are Healthy (90–100), Needs Attention (70–89), Degraded (40–69), and Critical (0–39). The report includes the actual rules and deductions used for that analysis.

## Optional Gemini flow

Gemini is configured on the backend only. If `GEMINI_API_KEY` is absent, blank, or the request fails, deterministic explanations remain available. When Gemini is used, the request contains only the finding category, severity, and a coarse issue type. It does not include dataset values, column names, titles/details, or uploaded source snippets. See [Environment](ENVIRONMENT.md) and [Security](SECURITY.md).

## Historical prototype files

The root `app.py` is a leftover Streamlit scaffold and is not the current application entry point. The current local startup procedure is documented in the [root README](../README.md).
