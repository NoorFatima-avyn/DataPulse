# Architecture

## Data flow
1. `loader` reads two CSVs (and optional code file) into DataFrames / text.
2. Three independent analyzers each return a list of `Finding` objects:
   - `schema_diff.compare_schema(old, new)`
   - `quality.compare_quality(old, new)`
   - `drift.detect_drift(old, new)`
3. `impact.trace_impact(code_text, findings)` annotates findings with `CodeReference`s and may raise severity.
4. `scoring.health_score(findings)` returns 0-100.
5. `report.to_markdown(...)` / `to_json(...)` export; `explain.explain(findings)` adds plain-language text.
6. `app.py` (Streamlit) only orchestrates and displays. **No analysis logic lives in the UI.**

## Core contract: `Finding`
Defined in `datapulse/models.py`. Every analyzer returns the same shape, so engine and UI can be built in parallel by two people.

| Field | Meaning |
|---|---|
| `category` | `schema` / `quality` / `drift` |
| `severity` | `critical` / `warning` / `info` |
| `column` | affected column or `None` for dataset-level |
| `title` | short headline |
| `detail` | one-sentence explanation with numbers |
| `old_value`, `new_value` | the metric before / after |
| `code_refs` | list of `CodeReference(line, snippet)` filled by `impact` |

## Severity rules (starting point, tune on sample data)
- **Critical:** column removed/renamed, type changed, missing rate up by >10 points, PSI > 0.25
- **Warning:** missing up 2-10 points, PSI 0.1-0.25, duplicates up, row count changes >20%
- **Info:** column added, minor shifts
- **Escalation:** a Warning on a column used in the user's code becomes Critical.

## Score
- Base formula: `score = 100 - (15 x critical + 5 x warning + 1 x info)`, clamped to `0-100`, computed on deduplicated findings (keyed by `(category, column, normalized_title)`).
- Severity penalty caps prevent minor/moderate findings from saturating the score to zero: `info` capped at `10`, `warning` capped at `35`, `critical` capped at `100`.
- Health status bands: `90-100` (`Healthy`), `70-89` (`Needs Attention`), `40-69` (`Degraded`), `0-39` (`Critical`).
- `scoring.evaluate_health(findings)` returns the full `HealthScoreResult` breakdown; `scoring.health_score(findings)` returns the integer score.

## Design decisions to record as we go
- Why PSI (standard drift measure in credit/ML monitoring) and not only mean shift.
- Why `ast` and not regex for code scanning.
- Why Gemini is optional with a deterministic fallback (demo must never depend on the network).
