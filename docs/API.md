# DataPulse API

The browser calls the FastAPI service directly. The default local API base URL is `http://localhost:8000`; the frontend configures this with `NEXT_PUBLIC_DATAPULSE_API_URL`.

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

The endpoint returns HTTP `200` with:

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
| `413 Payload Too Large` | Request body exceeds its configured limit, or the combined uploaded file sizes exceed it. |
| `415 Unsupported Media Type` | A required CSV filename is not `.csv`, or `code_file` is not `.py`/`.ipynb`. |
| `422 Unprocessable Entity` | Required multipart fields are missing, or uploaded content is invalid (including malformed CSV, invalid encoding, or invalid notebook JSON). |
| `500 Internal Server Error` | Invalid upload-limit configuration or an unexpected analysis failure. The API returns a generic analysis error rather than engine internals. |

The API does not expose raw exception messages for file-content or analysis failures. Framework-level request validation errors may include a `detail` array instead of a string.

## Upload limits

`DATAPULSE_MAX_UPLOAD_BYTES` sets the maximum complete request-body size, including multipart overhead and all uploaded files together. The default is `20971520` bytes (20 MiB); the allowed range is 1 byte to `104857600` bytes (100 MiB). The API also checks the combined file sizes. The underlying loader's per-file limit is 100 MiB, and CSV input is limited to 500 columns.

## CORS

`DATAPULSE_CORS_ORIGINS` is a comma-separated list of browser origins. Its default is `http://localhost:3000`. CORS allows `GET` and `POST`, the `Content-Type` request header, and does not allow credentials. Set the exact frontend origin(s) required by the deployment.

See [Environment configuration](ENVIRONMENT.md) for settings and [Security](SECURITY.md) for deployment guidance.
