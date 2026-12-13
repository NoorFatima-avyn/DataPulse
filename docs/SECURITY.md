# Security and privacy

DataPulse is a deliberately public, no-login student-project MVP. It has no accounts, user database, persistent uploads, per-user quotas, or access-control boundary. Anyone who can reach the Vercel backend function can submit analyses. The limits below reduce accidental resource use, but they do not provide identity, fairness, or a guarantee against a determined denial of service.

## Public request and resource controls

- The complete multipart request is capped at 4 MiB by default, including files and multipart overhead, to remain below Vercel's standard 4.5 MB function body limit.
- The optional 20 MiB public-beta request-body limit requires `VERCEL_SUPPORT_LARGE_REQUEST_BODY=1` and 4 GB Performance memory. It is not guaranteed on every plan and is not enabled by this repository.
- Each CSV defaults to at most 100,000 data rows and 500,000 data cells, plus the existing 500-column limit.
- A process-local rolling rate limit allows 30 analysis attempts per 60 seconds by default.
- One request per process may be receiving or analyzing at a time by default. Excess concurrent requests to that process receive `503`; exhausted process-local budgets receive `429` with `Retry-After`.
- The request body must be received within 120 seconds by default; otherwise the API returns `408`.
- Limits can be tuned through backend environment settings, within validated maximums. Keep the 4 MiB default unless the Vercel beta and memory requirements have been confirmed and configured.

Rate counts and concurrency are process-local. A single process shares its budget among callers, but Vercel can run multiple function instances, each with independent state; cold starts/recycles reset it. These are not global, per-user, or per-IP limits. There are no account-level quotas. DataPulse does not rely on or trust `X-Forwarded-For` to identify a caller.

This design intentionally avoids an IP-based limit that could be spoofed or collapse all requests behind a proxy into one apparent address. A process's budget can be consumed by callers it serves, affecting other visitors routed to that same process. Do not describe it as deployment-wide or per-user protection.

## Uploaded data and code

- CSVs and optional code are sent directly from the browser to FastAPI and processed for that request. DataPulse does not retain uploads or analysis history.
- The API spools request bodies in a scoped temporary file (spilling to the function's temporary filesystem above 1 MiB) and closes uploaded file streams in a `finally` block after route handling. Vercel's function filesystem is ephemeral, not durable storage; host-level cleanup after crashes is outside the application's guarantees.
- Analysis responses include `Cache-Control: no-store`. The report may contain dataset-derived category summaries, finding values, filenames, and code-reference snippets. Treat responses and user-downloaded reports as sensitive.
- Uploaded `.py` and `.ipynb` code is statically parsed to find supported column references. It is never imported or executed; notebook markdown and output cells are ignored.
- CSV validation rejects malformed structures and unsupported encodings. Notebook parsing rejects invalid JSON. API errors for invalid data are generic and do not echo raw file contents.
- Filenames are reduced to a basename and are not used as filesystem paths.

The byte, row, and cell caps reduce but do not eliminate memory/CPU amplification: parsing, profiling, and drift calculations allocate more memory than the source CSV, and work is synchronous. The upload timeout covers receipt of the body only; there is no hard CPU execution timeout for analysis. Concurrency and shape caps bound routine work but cannot guarantee availability under abuse.

## Gemini and secrets

Gemini is disabled by default. `GEMINI_API_KEY` is absent from the sample `.env`. When deliberately enabled, configure it as a protected Vercel project environment secret and only backend Python code reads it. It must not be prefixed `NEXT_PUBLIC_` or included in frontend code. Vercel Services environment variables are project-level rather than service-scoped in the documented configuration, so the secret is available to server runtimes in this project; do not assume service-level isolation. The backend sends only allow-listed category, severity, and coarse issue-type metadata; it does not send dataset values, column names, finding text, or uploaded source.

The API key is sent to Google's Gemini endpoint from the backend and is not included in reports or frontend code. Never expose it through a `NEXT_PUBLIC_*` variable. `NEXT_PUBLIC_DATAPULSE_API_URL` is local-development-only; it is not used in production.

## Network and hosting

- Production frontend and backend routes share one origin, so production browser requests do not need CORS. `DATAPULSE_CORS_ORIGINS` is retained only for separately run local development. Same-origin routing does not authenticate API callers.
- Do not enable trust in arbitrary forwarded headers. If a future feature uses client IPs, first establish the hosting proxy's documented header and trusted-proxy ranges.
- There is no authentication or global rate limiter; the in-process budget is only a per-process guard. Do not describe it as a deployment-wide limit.
- FastAPI's `/docs` and `/openapi.json` are enabled by default; they expose the API schema, not uploaded data. Disable them only if they are not useful for the deployed MVP.

## Failures and operations

Unexpected analysis errors return a generic `500` message; logs record the exception class rather than its message or file content. Invalid uploads receive generic validation details. Analysis is synchronous and not persisted: a service restart or request failure interrupts the job, and the visitor must upload again.

Monitor Vercel function memory, duration, request status, and invocation errors. Do not log request bodies, dataset values, code, API keys, or full reports. Reassess the limits before increasing upload size, concurrency, or rate budget.
