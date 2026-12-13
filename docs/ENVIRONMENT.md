# Environment configuration

DataPulse has backend-only configuration for the API, upload limits, and optional Gemini explanations, plus one public frontend setting for the API URL.

## Backend

From the repository root, copy `.env.example` to `.env`. The example values are safe placeholders:

```dotenv
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-2.0-flash
DATAPULSE_CORS_ORIGINS=http://localhost:3000
DATAPULSE_MAX_UPLOAD_BYTES=20971520
```

| Variable | Required | Default / example | Purpose |
|---|---:|---|---|
| `GEMINI_API_KEY` | No | Unset | Enables optional Gemini explanations when a valid key is provided. Keep this secret and only configure it on the backend. |
| `GEMINI_MODEL` | No | `gemini-2.0-flash` | Gemini model name used by the backend when a key is configured. A blank value uses the default. |
| `DATAPULSE_CORS_ORIGINS` | No | `http://localhost:3000` | Comma-separated browser origins allowed by FastAPI CORS. |
| `DATAPULSE_MAX_UPLOAD_BYTES` | No | `20971520` (20 MiB) | Maximum total multipart request size. Valid values are 1 through 104857600 bytes (100 MiB). |

`GEMINI_API_KEY` is optional: without it, the deterministic local explanation and action generation remains active. Gemini uses a 10-second request timeout; failures fall back to the local explanation. The key must never be added to a frontend variable, committed, or included in client-side code.

The API reads CORS origins when `api.main` creates its FastAPI app, and reads the request-size setting while handling requests. Load `.env` before importing the app:

```powershell
uvicorn api.main:app --reload --env-file .env
```

`datapulse.explain` also calls `load_dotenv` for optional Gemini configuration. The API command above makes all backend settings available before application initialization.

## Frontend

From `frontend/`, copy `.env.example` to `.env.local`:

```dotenv
NEXT_PUBLIC_DATAPULSE_API_URL=http://localhost:8000
```

`NEXT_PUBLIC_DATAPULSE_API_URL` is intentionally exposed to the browser. It must contain only the API base URL, never credentials, keys, or other secrets. Restart the Next.js development server after changing it.

The backend's `DATAPULSE_CORS_ORIGINS` must include the exact origin serving the frontend. For the default local development setup, that is `http://localhost:3000`.

## Public and secret values

- **Backend secrets:** `GEMINI_API_KEY` and any deployment credentials. Store them in a secret manager or protected server environment for deployment.
- **Public frontend configuration:** `NEXT_PUBLIC_DATAPULSE_API_URL`. Next.js exposes variables with the `NEXT_PUBLIC_` prefix to browser code.
- **Non-secret backend settings:** CORS origins, upload-size limit, and Gemini model selection. Configure these server-side; do not put them in the frontend `.env.local`.

Do not commit `.env` or `.env.local`. Start from the checked-in `.env.example` files, which contain placeholders only.
