# DataPulse frontend

The Next.js App Router dashboard sends uploaded files directly to the FastAPI
backend. It does not proxy uploads through Next.js routes.

## Local development

1. Copy `.env.example` to `.env.local`. The local API base defaults to
   `http://localhost:8000`; override `NEXT_PUBLIC_DATAPULSE_API_URL` if the
   separately running FastAPI server uses another local origin. Production
   requests always use the same-origin `/api/v1/analyze` path.
2. From the repository root, start FastAPI separately when not using Vercel
   Services locally:

   ```powershell
   uvicorn api.main:app --reload --env-file .env
   ```

3. From this directory, install dependencies and start the frontend:

   ```powershell
   npm ci
   npm run dev
   ```

FastAPI allows `http://localhost:3000` by default for local CORS. Alternatively,
run both services together with `vercel dev` from the repository root.

The dashboard displays only values returned by the analysis API. Uploaded Python
and notebook files are sent to the backend for static analysis; they are not
executed by the frontend.

For complete backend and deployment instructions, see the root
[README](../README.md), [API documentation](../docs/API.md), and
[Environment configuration](../docs/ENVIRONMENT.md).

## Checks

```powershell
npm test
npm run lint
npm run build
```
