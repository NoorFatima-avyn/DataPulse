# DataPulse — Dataset Health & Change-Impact Monitor

> Datasets change silently. DataPulse tells you **what changed**, **how bad it is**, and **which of your code will break because of it**.

Built for **AWS x IEEE HACKDAY, NUTECH, 15 December 2026**.

<!-- TODO: add screenshot / demo GIF here -->

## Problem Statement
Datasets change silently between versions: columns are renamed or dropped, missing values creep in, formats change, distributions drift. These changes break reports and machine-learning pipelines, and the failure is usually found late, after a model has already degraded.
**Intended users:** students, data analysts and ML engineers who receive updated CSV exports and need to know quickly whether it is safe to retrain or rerun their analysis.

## Solution Overview
Upload two versions of a CSV (and optionally the Python script or notebook that consumes it). DataPulse:

1. **Compares structure:** added, removed, renamed (heuristic) columns and type changes.
2. **Measures quality:** missing values, duplicate rows, row-count changes.
3. **Detects drift:** mean/spread shifts and Population Stability Index (PSI) for numeric and categorical columns.
4. **Scores health (0-100)** with Critical / Warning / Info severities.
5. **Traces change impact (our differentiator):** parses your code with Python's `ast`, finds which changed columns it uses and on which line, and escalates severity.
6. **Explains in plain language** (optional Gemini; deterministic fallback when no key is set) and **exports a report** (Markdown / JSON).

### Why it is different
Most data-validation tools report *that* data changed. DataPulse connects the change to *your code*: "`age` went from 0% to 14% missing and `train.py` line 32 reads it".

## Status
- [ ] Schema diff
- [ ] Quality metrics
- [ ] Drift detection
- [ ] Health score
- [ ] Code-impact scanner
- [ ] Streamlit dashboard
- [ ] Report export
- [ ] Optional Gemini explanations

*(Tick these off as features land on `main`.)*

## Technology Stack
Python 3.10+, pandas, NumPy, SciPy, Streamlit, Plotly, `ast` (standard library), optional Google Gemini API via REST, pytest, Ruff.

## Architecture
```
 old.csv ─┐                                   ┌─> Streamlit dashboard
          ├─> loader ─> schema_diff ─┐        │   (gauge, findings, drift charts)
 new.csv ─┘             quality ──────┼─> findings ─> scoring ─┼─> report (MD/JSON)
                        drift ────────┘        ▲              └─> explain (Gemini / fallback)
 script.py / .ipynb ─────> impact (ast) ───────┘
```
See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Setup Instructions
```bash
git clone https://github.com/<org-or-user>/datapulse.git
cd datapulse
python -m venv .venv
# Windows (CMD): .venv\Scripts\activate
# Windows (PowerShell): .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-dev.txt   # optional: needed for pytest and ruff

# optional: AI explanations
cp .env.example .env        # then add your own GEMINI_API_KEY

python sample_data/make_samples.py   # creates demo CSVs + a consumer script
streamlit run app.py
pytest                               # run tests
ruff check .                         # run linter
```

## Demo
1. Upload `sample_data/customers_v1.csv` (old) and `customers_v2.csv` (new).
2. Optionally upload `sample_data/train.py`.
3. Watch the health score drop and open a finding to see the affected code line.

## Team Contributions
| Member | GitHub | Contributions |
|---|---|---|
| _Member A_ | @username | _e.g. analysis engine, scoring, impact scanner, tests_ |
| _Member B_ | @username | _e.g. Streamlit UI, charts, report export, docs, demo_ |

## AI-Assisted Development Disclosure
Project planning and the initial repository scaffolding (docs, structure) were prepared with AI assistance (Claude). Core implementation was written, tested and reviewed by the team. <!-- Edit to be accurate. If you use Kiro or AWS services, say how here. -->

## License
MIT. See [LICENSE](LICENSE).

## Acknowledgements
pandas, NumPy, SciPy, Streamlit, Plotly, Requests, python-dotenv, pytest, Ruff (each under its own license). Gemini API by Google (optional).
