# Security and privacy

DataPulse is a deliberately public, no-login student-project MVP. It has no accounts, user database, persistent uploads, per-user quotas, or access-control boundary. Anyone who can reach the Render API can submit analyses. The service-wide limits below reduce accidental and repeated consumption, but they do not provide identity, fairness, or a guarantee against a determined denial of service.

## Public request and resource controls

- The complete multipart request is capped at 20 MiB by default, including all files and multipart overhead.
- Each CSV defaults to at most 100,000 data rows and 500,000 data cells, plus the existing 500-column limit.
- A process-local rolling rate limit allows 30 analysis attempts per 60 seconds by default.
- One request may be receiving or analyzing at a time by default. Excess concurrent requests receive `503`; exhausted request budgets receive `429` with `Retry-After`.
- The request body must be received within 120 seconds by default; otherwise the API returns `408`.
- Limits can be tuned through backend environment settings, within validated maximums. Keep the Render defaults conservative until load-tested.

Rate counts and concurrency are in memory. All anonymous callers share one process's rate budget; it resets on restart and is not coordinated across multiple workers or instances. There are no account-level quotas. Render forwards inbound traffic through its load balancer, but DataPulse does not rely on or trust `X-Forwarded-For` to identify a caller. The application does not currently have a verified client-IP extraction contract. Render documents TLS termination and forwarding to the service in its [Web Services documentation](https://render.com/docs/web-services).

This design intentionally avoids an IP-based limit that could be spoofed or collapse all requests behind the proxy into one apparent address. The global budget can still be exhausted by any caller, affecting other visitors. Do not describe it as per-user protection.

## Uploaded data and code

- CSVs and optional code are sent directly from the browser to FastAPI and processed for that request. DataPulse does not retain uploads or analysis history.
- The API spools request bodies in a scoped temporary file and closes uploaded file streams in a `finally` block after route handling. Normal request/error cleanup is covered; host-level disk lifecycle, process crashes, and platform log retention remain deployment concerns.
- Analysis responses include `Cache-Control: no-store`. The report may contain dataset-derived category summaries, finding values, filenames, and code-reference snippets. Treat responses and user-downloaded reports as sensitive.
- Uploaded `.py` and `.ipynb` code is statically parsed to find supported column references. It is never imported or executed; notebook markdown and output cells are ignored.
- CSV validation rejects malformed structures and unsupported encodings. Notebook parsing rejects invalid JSON. API errors for invalid data are generic and do not echo raw file contents.
- Filenames are reduced to a basename and are not used as filesystem paths.

The byte, row, and cell caps reduce but do not eliminate memory/CPU amplification: parsing, profiling, and drift calculations allocate more memory than the source CSV, and work is synchronous. The upload timeout covers receipt of the body only; there is no hard CPU execution timeout for analysis. Concurrency and shape caps bound routine work but cannot guarantee availability under abuse.

## Gemini and secrets

Gemini is disabled by default. `GEMINI_API_KEY` is absent from the sample `.env` and Render Blueprint. When deliberately enabled, configure a real key only as a protected Render environment variable. The backend sends only allow-listed category, severity, and coarse issue-type metadata; it does not send dataset values, column names, finding text, or uploaded source.

The API key is sent to Google's Gemini endpoint from the backend and is not included in reports or frontend code. Never put it in Vercel or a `NEXT_PUBLIC_*` variable. `NEXT_PUBLIC_DATAPULSE_API_URL` is intentionally public and should contain only the Render HTTPS URL.

## Network and hosting

- Use the HTTPS URL assigned by Render for the API and the HTTPS Vercel frontend URL. Render terminates inbound TLS at its load balancer and forwards to the service over HTTP; the service must bind to `0.0.0.0` and `$PORT`.
- Configure `DATAPULSE_CORS_ORIGINS` with the exact deployed Vercel origin. CORS controls browser response access; it does not authenticate callers or stop direct HTTP clients. Avoid broad origins.
- Do not enable trust in arbitrary forwarded headers. If a future feature uses client IPs, first establish the hosting proxy's documented header and trusted-proxy ranges.
- There is no authentication or gateway-level rate limiter; the in-process budget is the only API rate limit. Do not imply that Vercel protects the Render API: the browser calls Render directly.
- FastAPI's `/docs` and `/openapi.json` are enabled by default; they expose the API schema, not uploaded data. Disable them only if they are not useful for the deployed MVP.

## Failures and operations

Unexpected analysis errors return a generic `500` message; logs record the exception class rather than its message or file content. Invalid uploads receive generic validation details. Analysis is synchronous and not persisted: a service restart or request failure interrupts the job, and the visitor must upload again.

Monitor Render memory, CPU, temporary disk, request status, and restart events. Do not log request bodies, dataset values, code, API keys, or full reports. Reassess the limits before increasing upload size, concurrency, rate budget, or instance count.
