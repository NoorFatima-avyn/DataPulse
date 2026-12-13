# Environment configuration

The public MVP has no login or user-specific settings. FastAPI reads resource limits and CORS configuration when the app is created; invalid limit values prevent startup. Gemini configuration is read by the analysis flow from the backend environment.

## Backend variables

`.env.example` contains local defaults and no Gemini key. Copy it to `.env` for local development. Render receives configuration through the service environment and the root `render.yaml` Blueprint.

| Variable | Default | Valid range / use |
|---|---:|---|
| `DATAPULSE_CORS_ORIGINS` | `http://localhost:3000` | Comma-separated, exact browser origins. In Render, set the actual Vercel HTTPS origin. |
| `DATAPULSE_MAX_UPLOAD_BYTES` | `20971520` (20 MiB) | 1–20,971,520 bytes for the complete multipart request, including overhead and all files. |
| `DATAPULSE_MAX_CSV_ROWS` | `100000` | 1–1,000,000 data rows per CSV; header excluded. |
| `DATAPULSE_MAX_CSV_CELLS` | `500000` | 1–2,000,000 data cells per CSV (`data rows × columns`); header excluded. |
| `DATAPULSE_RATE_LIMIT_REQUESTS` | `30` | 1–600 analysis requests allowed per rolling window per process. |
| `DATAPULSE_RATE_LIMIT_WINDOW_SECONDS` | `60` | 1–3,600 seconds. |
| `DATAPULSE_MAX_CONCURRENT_ANALYSES` | `1` | 1–4 simultaneous analysis requests per process, including request-body receipt. |
| `DATAPULSE_UPLOAD_TIMEOUT_SECONDS` | `120` | 1–600 seconds to receive the complete request body. It does not kill synchronous analysis work. |
| `GEMINI_API_KEY` | Unset | Optional backend secret. If unset or blank, deterministic explanations are used and Gemini is not called. |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Optional backend setting used only when a non-empty key is configured. |

The existing loader limit of 500 columns also applies. The default complete-request cap is more restrictive than the loader's 100 MiB standalone file ceiling. Keep the Render limits at their defaults until actual workload and instance memory have been measured.

The rate limit is a process-wide in-memory sliding window, not a per-user or per-IP quota. All anonymous visitors share it. It resets on restart and is not coordinated across processes/instances. DataPulse deliberately does not derive caller identity from `X-Forwarded-For`.

## Local backend

Copy `.env.example` to `.env`, then start from the repository root:

```powershell
uvicorn api.main:app --reload --env-file .env
```

Uvicorn loads the environment file before importing `api.main`; this matters because CORS and limit values are read when the FastAPI app is created. Leave `GEMINI_API_KEY` unset or blank to keep Gemini disabled.

## Render backend

The root `render.yaml` defines:

- Python runtime, selected by the root `.python-version` (`3.12`, matching CI).
- Build command: `pip install -r requirements.txt`.
- One instance and one worker; start command: `uvicorn api.main:app --host 0.0.0.0 --port $PORT --workers 1`.
- Health check: `/api/v1/healthz`.
- Conservative limits listed above.

When Render prompts for `DATAPULSE_CORS_ORIGINS`, enter the actual HTTPS origin assigned to the deployed Vercel project. No hosting URL is prefilled or assumed. To enable Gemini, add `GEMINI_API_KEY` as a protected Render secret only; the key is intentionally absent from the sample environment and Render Blueprint.

The Blueprint sets one Render instance and one Uvicorn worker. The rate and concurrency controls are process-local and do not coordinate if the service is scaled out or the worker count is raised.

## Frontend and Vercel

For local development, copy `frontend/.env.example` to `frontend/.env.local`. It points to localhost only.

For Vercel:

1. Select the repository and set **Root Directory** to `frontend`.
2. Select Node.js 22, use `npm ci` for installation and `npm run build` for the build command.
3. After the Render service is created, configure `NEXT_PUBLIC_DATAPULSE_API_URL` to the actual HTTPS URL Render assigned to it. Set it in each Vercel environment where the frontend is built.
4. Redeploy after changing it: Next.js embeds `NEXT_PUBLIC_*` values into browser code at build time.

The first Vercel build can be deployed before setting the API URL; the application needs it only when the user submits a dataset. This allows you to obtain the real Vercel origin before creating the Render Blueprint and setting `DATAPULSE_CORS_ORIGINS`.

`NEXT_PUBLIC_DATAPULSE_API_URL` is intentionally public and must contain only the backend URL, never credentials or keys. Do not set `GEMINI_API_KEY` in Vercel or under any `NEXT_PUBLIC_*` name.

## Secret handling

- Keep Gemini and deployment secrets exclusively in Render's backend environment or a protected secret manager.
- The frontend API URL is public configuration, not a secret.
- Do not commit `.env` or `.env.local`; the checked-in examples contain no real credentials.
