# Environment configuration

The public MVP has no login or user-specific settings. FastAPI reads resource limits and CORS configuration when the app is created; invalid limit values prevent startup. Gemini configuration is read by the analysis flow from the backend environment.

## Backend variables

`.env.example` contains local defaults and no Gemini key. Copy it to `.env` for local development. Vercel receives production configuration through the backend project's environment variables.

| Variable | Default | Valid range / use |
|---|---:|---|
| `DATAPULSE_CORS_ORIGINS` | `http://localhost:3000` | Comma-separated, exact browser origins. On the backend Vercel project, set the actual frontend HTTPS origin(s) per environment. |
| `DATAPULSE_MAX_UPLOAD_BYTES` | `4194304` (4 MiB) | 1–20,971,520 bytes for the complete multipart request, including overhead and all files. The 20 MiB maximum requires Vercel's public-beta large-request option and 4 GB Performance memory. |
| `DATAPULSE_MAX_CSV_ROWS` | `100000` | 1–1,000,000 data rows per CSV; header excluded. |
| `DATAPULSE_MAX_CSV_CELLS` | `500000` | 1–2,000,000 data cells per CSV (`data rows × columns`); header excluded. |
| `DATAPULSE_RATE_LIMIT_REQUESTS` | `30` | 1–600 analysis requests allowed per rolling window per process. |
| `DATAPULSE_RATE_LIMIT_WINDOW_SECONDS` | `60` | 1–3,600 seconds. |
| `DATAPULSE_MAX_CONCURRENT_ANALYSES` | `1` | 1–4 simultaneous analysis requests per process, including request-body receipt. |
| `DATAPULSE_UPLOAD_TIMEOUT_SECONDS` | `120` | 1–600 seconds to receive the complete request body. It does not kill synchronous analysis work. |
| `GEMINI_API_KEY` | Unset | Optional backend secret. If unset or blank, deterministic explanations are used and Gemini is not called. |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Optional backend setting used only when a non-empty key is configured. |

The existing loader limit of 500 columns also applies. The default complete-request cap is more restrictive than the loader's 100 MiB standalone file ceiling. It is intentionally 4 MiB to fit under Vercel's standard 4.5 MB request-body limit, including multipart overhead. The default cap is conservative but still subject to memory and analysis-time costs.

The rate limit is an in-memory sliding window per process, not a per-user, per-IP, or deployment-wide quota. Callers routed to the same Vercel process share its counter; other instances have independent counters, and recycled processes start fresh. DataPulse deliberately does not derive caller identity from `X-Forwarded-For`.

## Local backend

Copy `.env.example` to `.env`, then start from the repository root:

```powershell
uvicorn api.main:app --reload --env-file .env
```

Uvicorn loads the environment file before importing `api.main`; this matters because CORS and limit values are read when the FastAPI app is created. Leave `GEMINI_API_KEY` unset or blank to keep Gemini disabled.

## Vercel projects

Create two projects connected to the same GitHub repository. Do not invent a URL; obtain each HTTPS origin from the deployed project and enter it in the other project's environment settings.

### Project 1 — Frontend

- **Git Repository:** `NoorFatima-avyn/DataPulse`
- **Production Branch:** `phase-2-web-app`
- **Root Directory:** `frontend`
- **Framework Preset:** Next.js
- **Node.js Version:** 22
- **Install Command:** `npm ci`
- **Build Command:** `npm run build`
- **Output Directory:** leave the default/blank
- **Environment:** `NEXT_PUBLIC_DATAPULSE_API_URL` = actual backend project's HTTPS origin. Configure the environments where this frontend is built and redeploy after changes; Next.js embeds this public value at build time.

For local development, copy `frontend/.env.example` to `frontend/.env.local`; the checked-in value points to localhost only.

### Project 2 — Backend

- **Git Repository:** `NoorFatima-avyn/DataPulse`
- **Production Branch:** `phase-2-web-app`
- **Root Directory:** repository root (`.`)
- **Framework Preset:** FastAPI (Python)
- **Python Version:** 3.12, selected by the checked-in `.python-version`
- **Install Command:** use Vercel's Python dependency installation from root `requirements.txt` (do not override)
- **Build Command:** leave the default/blank
- **Environment:** `DATAPULSE_CORS_ORIGINS` = actual frontend HTTPS origin(s), set for Production after the frontend is deployed. Add exact Preview origins only if preview deployments need browser access. This variable is required at Vercel startup; the local fallback remains `http://localhost:3000`.
- `pyproject.toml` pins Vercel's entrypoint to `api.main:app`. Runtime dependencies are in `requirements.txt`; the Python tests and Ruff are only in `requirements-dev.txt`.
- Set `DATAPULSE_MAX_UPLOAD_BYTES=4194304` for the standard Vercel body limit. Leave `VERCEL_SUPPORT_LARGE_REQUEST_BODY` unset unless deliberately enabling the beta.

Deploy the frontend once to obtain its actual origin, configure that origin in the backend's `DATAPULSE_CORS_ORIGINS`, then deploy the backend. Set the resulting backend origin in the frontend's `NEXT_PUBLIC_DATAPULSE_API_URL` and redeploy the frontend.

#### Optional Vercel 20 MiB request-body beta

Vercel's standard function request-body ceiling is 4.5 MB. Do not enable the beta by default. If (and only if) the backend project's dashboard confirms the beta is available for its plan:

1. Set `VERCEL_SUPPORT_LARGE_REQUEST_BODY=1` in the backend project environment(s) where it is being tested/enabled.
2. Set the backend function's **Performance Memory** to **4 GB**.
3. Set `DATAPULSE_MAX_UPLOAD_BYTES=20971520` (20 MiB) in the same backend environment.

The beta is project/environment-scoped, plan-dependent, and not guaranteed to be available. The limit applies to the complete multipart body including overhead, so individual files together must be smaller than 20 MiB. Without all required settings, keep the 4 MiB application default.

Platform references: [FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi), [Python version selection](https://vercel.com/docs/functions/runtimes/python/python-version), [Vercel function limits](https://vercel.com/docs/functions/limitations), and the [20 MiB request-body beta announcement](https://vercel.com/changelog/vercel-functions-now-support-request-bodies-up-to-20mib).

`NEXT_PUBLIC_DATAPULSE_API_URL` is intentionally public and must contain only the backend URL, never credentials or keys. Set `GEMINI_API_KEY` only as a protected backend Vercel environment variable; never set it in the frontend project or under any `NEXT_PUBLIC_*` name.

## Secret handling

- Keep Gemini and deployment secrets exclusively in the backend Vercel project's protected environment or a protected secret manager.
- The frontend API URL is public configuration, not a secret.
- Do not commit `.env` or `.env.local`; the checked-in examples contain no real credentials.
