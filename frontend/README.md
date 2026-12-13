# DataPulse frontend

The Next.js App Router dashboard sends uploaded files directly to the FastAPI
backend. It does not proxy uploads through Next.js routes.

## Local development

1. Copy `.env.example` to `.env.local`. Set
   `NEXT_PUBLIC_DATAPULSE_API_URL` to the FastAPI server URL if it differs
   from the local default, `http://localhost:8000`.
2. From this directory, install dependencies and start the frontend:

   ```powershell
   npm ci
   npm run dev
   ```

3. Configure the backend's `DATAPULSE_CORS_ORIGINS` to include the frontend
   origin, normally `http://localhost:3000`.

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
