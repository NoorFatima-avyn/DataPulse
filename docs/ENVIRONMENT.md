# Environment configuration

The public MVP has no login or user-specific settings. FastAPI reads resource limits and local CORS configuration when the app is created; invalid limit values prevent startup. Gemini configuration is read by the backend analysis flow.

## Local-development variables

`.env.example` contains local defaults and no credentials. Copy it to `.env` for local development. `frontend/.env.example` contains the local frontend API origin. Neither file is a Vercel production configuration template.

| Variable | Default | Valid range / use |
|---|---:|---|
| `DATAPULSE_CORS_ORIGINS` | `http://localhost:3000` | Local-only comma-separated browser origins for separately run frontend and backend processes. Same-origin Vercel traffic does not need it. |
| `DATAPULSE_MAX_UPLOAD_BYTES` | `4194304` (4 MiB) | 1–20,971,520 bytes for the complete multipart request, including overhead and all files. The 20 MiB maximum requires Vercel's public-beta large-request option and 4 GB Performance memory. |
| `DATAPULSE_MAX_CSV_ROWS` | `100000` | 1–1,000,000 data rows per CSV; header excluded. |
| `DATAPULSE_MAX_CSV_CELLS` | `500000` | 1–2,000,000 data cells per CSV (`data rows × columns`); header excluded. |
| `DATAPULSE_RATE_LIMIT_REQUESTS` | `30` | 1–600 analysis requests allowed per rolling window per process. |
| `DATAPULSE_RATE_LIMIT_WINDOW_SECONDS` | `60` | 1–3,600 seconds. |
| `DATAPULSE_MAX_CONCURRENT_ANALYSES` | `1` | 1–4 simultaneous analysis requests per process, including request-body receipt. |
| `DATAPULSE_UPLOAD_TIMEOUT_SECONDS` | `120` | 1–600 seconds to receive the complete request body. It does not kill synchronous analysis work. |
| `GEMINI_API_KEY` | Unset | Optional backend secret. If unset or blank, deterministic explanations are used and Gemini is not called. Never prefix it with `NEXT_PUBLIC_`. |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Optional backend setting used only when a non-empty key is configured. |

The existing loader limit of 500 columns also applies. The default complete-request cap is more restrictive than the loader's 100 MiB standalone file ceiling. It is intentionally 4 MiB to fit under Vercel's standard 4.5 MB request-body limit, including multipart overhead. The default cap is conservative but still subject to memory and analysis-time costs.

The rate limit is an in-memory sliding window per process, not a per-user, per-IP, or deployment-wide quota. Callers routed to the same Vercel process share its counter; other instances have independent counters, and recycled processes start fresh. DataPulse deliberately does not derive caller identity from `X-Forwarded-For`.

## Run locally as separate processes

Copy `.env.example` to `.env`, then start from the repository root:

```powershell
uvicorn api.main:app --reload --env-file .env
```

Uvicorn loads the environment file before importing `api.main`; this matters because CORS and limit values are read when the FastAPI app is created. Leave `GEMINI_API_KEY` unset or blank to keep Gemini disabled.

In another terminal, copy `frontend/.env.example` to `frontend/.env.local`, then start the frontend from `frontend/`:

```powershell
Set-Location frontend
npm ci
npm run dev
```

This explicitly configures browser requests to use `http://localhost:8000` by default, while FastAPI allows `http://localhost:3000` by default. To run both Vercel services on one local origin instead, use `vercel dev` from the repository root (or `vercel dev --local`).

## Vercel production configuration

Use **one Vercel account**, **one project**, this **one connected GitHub repository**, and the single production domain assigned to that project. The project root is the repository root. The root `vercel.json` declares two services in that project:

- **Frontend service:** root `frontend/`, framework `nextjs`.
- **Backend service:** root `./` (repository root), framework `fastapi`, entrypoint `api.main:app`. The root `requirements.txt` supplies runtime dependencies; `.python-version` selects Python 3.12.
- **Routing:** the first rewrite sends `/api/(.*)` to FastAPI; the second sends all other paths to Next.js. The backend receives the original path, preserving `/api/v1/healthz` and `/api/v1/analyze`.

There are **no required production application environment variables** for this configuration. `DATAPULSE_MAX_UPLOAD_BYTES` defaults to 4 MiB, under Vercel's standard 4.5 MB request-body limit. Do not set `NEXT_PUBLIC_DATAPULSE_API_URL` in the Vercel project; the frontend uses a same-origin relative request in production.

### Dashboard setup

1. In the Vercel dashboard, create **one** project by importing `NoorFatima-avyn/DataPulse`. Keep the project **Root Directory** at the repository root (`.`), not `frontend/`.
2. Set the **Production Branch** to `phase-2-web-app`. Use the one project for both services; do not create or connect a second project.
3. Keep the checked-in root `vercel.json`. Its per-service `framework` settings select Next.js and FastAPI, and its rewrites configure routing. Do not add a competing project-level framework/build/install/output override; framework-specific defaults use `frontend/package.json` and root `requirements.txt`.
4. In the project's **Domains** settings, assign the single production domain you intend to use. Both `/` and `/api/*` use this same domain and deployment URL.
5. Ensure **Enable access to System Environment Variables** is on so Vercel sets `VERCEL=1`; the backend then omits CORS middleware in the deployment runtime.
6. In **Environment Variables**, no application variable is required for production. Do not add `NEXT_PUBLIC_DATAPULSE_API_URL` or `DATAPULSE_CORS_ORIGINS`; the browser calls the same origin and the API does not require CORS for that traffic.
7. Confirm Vercel Services is enabled/available for the project in your dashboard before deploying. Vercel currently documents Services as Beta on all plans; this repository uses the current `services` key, not `experimentalServices`.

### Optional Gemini

If Gemini explanations are wanted, add `GEMINI_API_KEY` as a protected **Secret** for the necessary Vercel environments, and optionally set `GEMINI_MODEL`. Keep the key unset to retain deterministic explanations. The frontend source does not reference the key and `NEXT_PUBLIC_` is not used. Vercel's documented Services model uses project-level environment variables, not per-service environment scopes; the secret may be present in server runtimes for both services, though only Python backend code reads it. Do not treat this as service-level secret isolation; if that isolation is required, leave Gemini disabled.

### Vercel Services Beta

Vercel currently documents Services as **Beta on all plans**. Confirm that the feature and the `services` configuration are available in your dashboard before setup. This repository does not use the older `experimentalServices` configuration.

Official references: [Vercel Services](https://vercel.com/docs/services), [Services routing](https://vercel.com/docs/services/routing), [Service configuration](https://vercel.com/docs/services/config-reference), [FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi), [Python version](https://vercel.com/docs/functions/runtimes/python/python-version), and [Vercel environment variables](https://vercel.com/docs/environment-variables).

## Secret handling

- Keep Gemini unset unless needed; if enabled, store it as a protected Vercel Secret and never prefix it with `NEXT_PUBLIC_`.
- `NEXT_PUBLIC_DATAPULSE_API_URL` is only a local-development setting and must not contain credentials.
- Do not commit `.env` or `.env.local`; the checked-in examples contain no real credentials.
