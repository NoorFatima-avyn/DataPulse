# DataPulse API

In production, the browser calls the FastAPI service through the same-origin relative path `/api/v1/analyze`, routed by Vercel Services. For separate local Next.js and FastAPI processes, set `NEXT_PUBLIC_DATAPULSE_API_URL` in `frontend/.env.local` to the local API origin (default example: `http://localhost:8000`). The public MVP has no login or account-level quotas.

FastAPI's interactive documentation and OpenAPI schema are available at `/docs` and `/openapi.json` when the service is running.

## Endpoints

### `GET /api/v1/healthz`

Returns a simple process health response:

```json
{"status": "ok"}
```

### `POST /api/v1/analyze`

Submit a `multipart/form-data` request with:

| Field | Required | Content |
|---|---:|---|
| `old_csv` | Yes | Older dataset; filename must end in `.csv`. |
| `new_csv` | Yes | Newer dataset; filename must end in `.csv`. |
| `code_file` | No | Optional Python source (`.py`) or Jupyter notebook (`.ipynb`) for static column-reference analysis. |

The dataset files must contain valid UTF-8/UTF-8-SIG CSV. A CSV can contain at most 500 columns. Python and notebook uploads are parsed as source; they are never executed.

Example:

```sh
curl -X POST http://localhost:8000/api/v1/analyze \
  -F "old_csv=@sample_data/customers_v1.csv" \
  -F "new_csv=@sample_data/customers_v2.csv" \
  -F "code_file=@sample_data/train.py"
```

## Success response

The endpoint returns HTTP `200` with `Cache-Control: no-store`:

```json
{
  "report": {
    "metadata": {
      "tool": "...",
      "version": "...",
      "report_format_version": "...",
      "generated_at": "...",
      "old_dataset": "...",
      "new_dataset": "...",
      "code_sources": []
    },
    "summary": {
      "health_score": 0,
      "overall_status": "...",
      "total_findings": 0,
      "critical_count": 0,
      "warning_count": 0,
      "info_count": 0,
      "affected_code_findings_count": 0,
      "total_code_references": 0,
      "headline": "...",
      "recommended_actions": []
    },
    "health": {
      "score": 0,
      "status": "...",
      "total_findings": 0,
      "raw_findings_count": 0,
      "duplicate_findings_ignored": 0,
      "critical_count": 0,
      "warning_count": 0,
      "info_count": 0,
      "deductions_by_severity": {},
      "deductions_by_category": {},
      "top_findings": [],
      "explanation": "...",
      "scoring_rules": {},
      "finding_contributions": [],
      "score_overridden": false
    },
    "datasets": {
      "old": null,
      "new": null,
      "comparison": null
    },
    "findings": {
      "schema": [],
      "quality": [],
      "drift": [],
      "other": []
    },
    "code_impact": {
      "analyzed": false,
      "affected_columns": [],
      "total_references": 0,
      "impacts": []
    }
  },
  "markdown_report": "<Markdown report string>"
}
```

This is a schematic shape, not a valid fixture: scalar values are placeholders and nested profile/scoring objects are abbreviated. Actual responses contain values from the uploaded files. Top-level report fields are:

- `metadata`: tool/version and report-format version, generation timestamp, uploaded dataset basenames, and optional code-source basenames.
- `summary`: health score/status, finding counts, code-impact counts, headline, and findings-grounded recommended actions.
- `health`: starting score and final score, severity/category deductions, scoring rules, status thresholds, contributing findings, duplicate count, and explanation.
- `datasets`: old/new dataset profiles and their high-level comparison. A profile contains row and column counts, duplicate/missing summaries, memory size, and per-column profiles; comparison is `null` unless both profiles exist.
- `findings`: findings grouped into `schema`, `quality`, `drift`, and `other`. Finding entries include category, severity, optional column/title/detail and old/new values, code references, explanation, and recommended action.
- `code_impact`: whether code was analyzed, affected columns, reference count, and impacted findings with source references.
- `markdown_report`: Markdown rendering of the same analysis report.

Field-level response types are also defined in `frontend/src/lib/api-types.ts`. Optional explanation/title/detail values may be absent or `null`; profile and comparison fields may be `null` where the report model permits it.

## Errors

Errors use FastAPI's JSON error shape, typically `{"detail": "..."}`.

| Status | Meaning |
|---|---|
| `400 Bad Request` | Invalid `Content-Length` header, or the API could not inspect an uploaded file size. |
| `408 Request Timeout` | The request body was not fully received within the configured upload timeout. |
| `429 Too Many Requests` | The per-process analysis request budget is exhausted. `Retry-After` gives the number of seconds before retrying. |
| `413 Payload Too Large` | Request body exceeds its configured limit, combined uploaded files exceed the limit, or a CSV exceeds configured row/cell limits. |
| `415 Unsupported Media Type` | A required CSV filename is not `.csv`, or `code_file` is not `.py`/`.ipynb`. |
| `422 Unprocessable Entity` | Required multipart fields are missing, or uploaded content is invalid (including malformed CSV, invalid encoding, or invalid notebook JSON). |
| `503 Service Unavailable` | The configured number of concurrent analysis requests is already active. Includes `Retry-After: 1`. |
| `500 Internal Server Error` | Unexpected analysis failure. Invalid limit configuration prevents app startup. The API returns a generic analysis error rather than engine internals. |

The API does not expose raw exception messages for file-content or analysis failures. Framework-level request validation errors may include a `detail` array instead of a string.

## Upload limits

`DATAPULSE_MAX_UPLOAD_BYTES` limits the complete request body, including multipart overhead and all uploaded files together. The default is `4194304` bytes (4 MiB), conservatively below Vercel's standard 4.5 MB function request-body limit. It can be raised to a maximum of `20971520` bytes (20 MiB) only when the backend Vercel project has the public-beta large-request option enabled and its functions use 4 GB Performance memory. That option is not available on every plan. The loader's standalone per-file ceiling is 100 MiB, but the configured combined request cap applies first.

Each CSV is limited by default to 100,000 data rows and 500,000 data cells (`data rows × columns`); the header is excluded from the cell count. The existing 500-column limit also applies. Exceeding a configured row/cell limit returns a generic `413`.

The default rate limit is 30 `POST /api/v1/analyze` requests per 60 seconds per running process. All anonymous callers share this rolling window; requests are not attributed to an IP address or account. The default concurrency limit is one request per process from upload receipt through analysis response. Excess concurrent requests to that process receive `503` rather than being queued.

`DATAPULSE_UPLOAD_TIMEOUT_SECONDS` defaults to 120 seconds and bounds receipt of the complete request body. It does **not** forcibly stop synchronous pandas/analysis work after the body is received. Input shape limits and concurrency bound that work; configure any outer hosting/proxy response timeout with that limitation in mind.

## CORS

`DATAPULSE_CORS_ORIGINS` is a local-development setting for separately run frontend and backend processes; its default is `http://localhost:3000`. Production browser requests are same-origin through Vercel Services and do not require CORS configuration. CORS allows `GET` and `POST`, the `Content-Type` request header, and does not allow credentials. Do not use CORS as authentication or trust `X-Forwarded-For` for quotas.

See [Environment configuration](ENVIRONMENT.md) for settings and [Security](SECURITY.md) for deployment guidance.
