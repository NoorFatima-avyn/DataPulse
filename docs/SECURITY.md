# Security and privacy

This document describes the current implementation and deployment boundaries. It is not a security certification or a substitute for deployment-specific review.

## Uploaded data and code

- CSVs are sent from the browser to the configured FastAPI service, parsed for the analysis request, and used to construct the report returned to that browser. The application does not provide persistent dataset storage or analysis history.
- Upload sizes are limited at the request-body level (20 MiB by default, configurable up to 100 MiB), and the loader has a 100 MiB per-file limit. CSV files are limited to 500 columns.
- FastAPI spools incoming request bodies and upload files to temporary storage as needed. The endpoint closes its uploaded file streams in a `finally` block after handling the request. This is request cleanup, not a guarantee about host-level storage lifecycle, crash recovery, backups, or deployment logs.
- Uploaded `.py` files and notebook code cells are parsed with Python's AST-based static analysis to identify supported column references. They are never imported or executed; notebook markdown and output cells are ignored.
- The report can contain dataset-derived information such as column profiles, category summaries, finding values, filenames, and (when code analysis is used) code-reference snippets. Treat API responses and browser downloads as potentially sensitive and protect them accordingly.

## Gemini and third-party data

Gemini is optional and is called only by the backend when `GEMINI_API_KEY` is configured. The backend builds an allow-listed payload from the finding category, severity, and a coarse issue type. It does not send dataset values, column names, finding titles/details, uploaded code, or code snippets to Gemini.

The Gemini API key is sent to Google's API from the backend using the request header. It is not included in the frontend bundle or report. If Gemini is not configured or a request fails, DataPulse uses its deterministic local explanations and recommended actions.

## API access protections

The current FastAPI application does **not** implement API authentication, authorization, or rate limiting. CORS restricts which browser origins may read responses; CORS is not authentication and does not prevent non-browser clients from calling the API.

Before public production exposure:

1. Put the API behind TLS and an authenticated access layer appropriate to the deployment.
2. Add rate limiting and abuse controls at the gateway or service layer.
3. Keep the API reachable only from intended networks where feasible; configure exact CORS origins.
4. Enforce request-size limits at the reverse proxy/load balancer as well as in the application.
5. Use protected secret storage for `GEMINI_API_KEY`; do not expose it through `NEXT_PUBLIC_*` variables.
6. Review temporary-file permissions, disk capacity, lifecycle, backups, and host-level logging for the chosen runtime.
7. Avoid logging request bodies, dataset content, code, API keys, or full reports; use access controls and retention policies for any operational logs.
8. Use a restrictive deployment policy for outbound requests if external Gemini access is not intended.

## Error handling and logging

The API returns generic messages for unexpected analysis failures rather than returning engine exception details. Its unexpected-analysis log records the exception type, not the exception message or uploaded contents. Upload stream cleanup is attempted after request handling; if closing fails, the API logs a warning.

See [API](API.md) for request limits and status codes, and [Environment](ENVIRONMENT.md) for safe key configuration.
