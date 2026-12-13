# DataPulse architecture

The public MVP consists of one Vercel project with the existing Next.js browser application and Python FastAPI backend deployed together as Vercel Services from one GitHub repository. Both share one deployment URL and production domain. There are no accounts, login flow, user database, persistent uploads, or job queue. The browser calls the backend at the same origin; Next.js does not proxy uploads through an application route.

## Components

### Next.js frontend

`frontend/src/app/` contains the App Router page and shared styles. `frontend/src/components/` contains the dashboard, upload panel, score and finding views, comparison UI, and report download controls. `frontend/src/lib/api-client.ts` submits a `FormData` request to the configured API URL and validates the response against the TypeScript report types.

The browser renders the returned report and creates JSON/Markdown downloads from that response. In production its API requests use same-origin relative paths. For separate local Next.js/FastAPI processes, `NEXT_PUBLIC_DATAPULSE_API_URL` may explicitly point to the local API origin. The browser does not create fallback analysis metrics.

### FastAPI layer

`api/main.py` defines:

- `GET /api/v1/healthz` for a simple health check.
- `POST /api/v1/analyze` for the two CSV files and optional code file.

The API validates filename extensions and configured byte/row/cell limits, applies localhost CORS only for separately run local development, rate-limits analysis requests with a process-local sliding window, and admits only the configured number of concurrent requests. It bounds the time spent receiving the complete request body, maps loader errors to generic client responses, marks analysis responses `Cache-Control: no-store`, and closes uploaded temporary streams after the request. It returns a JSON object containing the structured report and its Markdown rendering.

The rate limit and concurrency guard are process-local, not global, per-user, or per-IP limits. Vercel can serve requests from multiple serverless instances; each process has its own counters and semaphore, and state may reset when an instance is recycled. DataPulse does not infer a client identity from `X-Forwarded-For`.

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
2. FastAPI applies the process-local rate and concurrency guards, enforces the request-body cap and body-receive timeout, and validates filename extensions.
3. `api.analysis.analyze_datasets` passes configured per-CSV row/cell caps to `loader.py`, which validates and loads the CSVs. `profiler.py` computes their profiles.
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

## Deployment

Create one Vercel project connected to this GitHub repository with the repository root as the project root and `phase-2-web-app` as its Production Branch. The root `vercel.json` declares two services: Next.js at `frontend/` (`framework: nextjs`) and FastAPI at `./` (`framework: fastapi`, `entrypoint: api.main:app`). The Python service uses Python 3.12 from `.python-version` and dependencies from root `requirements.txt`. Vercel Services is currently Beta; confirm it is available in the dashboard before setup.

The ordered top-level service rewrites send `/api/(.*)` to FastAPI first and `/(.*)` to Next.js second. Vercel preserves the request path, so `/api/v1/healthz` and `/api/v1/analyze` reach the existing FastAPI routes unchanged. All other paths, including `/` and frontend routes, are handled by Next.js. Browser API requests use the same-origin relative path; production does not require `NEXT_PUBLIC_DATAPULSE_API_URL` or cross-origin CORS configuration. The backend default upload cap is 4 MiB, below Vercel's standard 4.5 MB function request-body limit. Do not enable the optional 20 MiB beta by default.

Uploads are held in scoped `SpooledTemporaryFile` instances, which spill to the runtime's temporary filesystem above 1 MiB and are closed after processing. Vercel's function filesystem is ephemeral; it is not persistent storage. The analysis is synchronous, and the in-process rate and concurrency controls do not coordinate across Vercel function instances.

The analysis work is synchronous in the API process. Request-body timeout and input/concurrency limits bound normal work, but there is no hard CPU timeout or durable job handling. A function timeout/recycle interrupts an in-flight analysis; users can submit it again. The runtime dependencies include pandas, NumPy, and SciPy. A sampled Python 3.12 Linux-wheel resolution of `requirements.txt` was 64.7 MiB compressed and 211.5 MiB expanded, below Vercel's standard 500 MB uncompressed Python bundle limit. The requirements are not pinned, so these measurements can vary; this is a dependency-wheel estimate, not a measured final Vercel bundle.

## Historical prototype files

The root `app.py` is a leftover Streamlit scaffold and is not the current application entry point. The current local startup procedure is documented in the [root README](../README.md).
