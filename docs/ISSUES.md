# Starter issues (create these on GitHub, assign, label `engine` / `ui` / `docs`)

> **Historical planning document:** These starter issues record the original project backlog. Streamlit-related items describe the earlier prototype and are not instructions for the current application. See the [current README](../README.md) and [architecture](ARCHITECTURE.md).

| # | Title | Owner | Label |
|---|---|---|---|
| 1 | Define `Finding` / `CodeReference` models and agree on severity rules | both | engine |
| 2 | Schema diff: added / removed / type-changed columns | A | engine |
| 3 | Rename heuristic (name similarity + dtype + value overlap) | A | engine |
| 4 | Quality: missing rate, duplicates, row count | A | engine |
| 5 | Drift: numeric mean/std shift and PSI | A | engine |
| 6 | Drift: categorical PSI and new/missing categories | A | engine |
| 7 | Health score | A | engine |
| 8 | Impact scanner for `.py` using `ast` | A | engine |
| 9 | Impact scanner for `.ipynb` | A | engine |
| 10 | Streamlit upload flow and findings table | B | ui |
| 11 | Health gauge and severity summary | B | ui |
| 12 | Drift charts (before / after distributions) | B | ui |
| 13 | Markdown + JSON report export | B | ui |
| 14 | Gemini explanations with deterministic fallback | B | ui |
| 15 | Sample data generator and demo script | both | docs |
| 16 | README screenshots, demo video, fresh-clone test | B | docs |
| 17 | Unit tests for every analyzer | A | engine |
