# Team Plan

> **Historical planning document:** This plan describes the original project build. References to Streamlit, `app.py`, planned work, or demo tasks are historical and are not current setup or product instructions. See the [current README](../README.md) and [architecture](ARCHITECTURE.md).

## Judging criteria -> what we build for it
| Criterion | Marks | Our focus |
|---|---|---|
| Technical Implementation | 30 | Clean modules, tests, real stats (PSI), `ast` scanner |
| Creativity & Originality | 20 | **Change-impact tracing** tied to the user's own code |
| Open-Source Quality & Collaboration | 20 | PRs reviewed by the other member, issues, README, MIT, tests |
| Social Impact & Problem Relevance | 15 | Silent data drift breaks real pipelines; students and small teams lack tooling |
| UX & Demonstration | 15 | One-screen flow, health score gauge, rehearsed 3-minute demo |

The rulebook says a smaller, reliable project beats an ambitious broken one. **Scope rule: if the core flow is not solid, do not add features.**

## Work split (both must commit meaningfully)
| | Member A: Engine | Member B: Experience |
|---|---|---|
| Owns | `schema_diff`, `quality`, `drift`, `scoring`, `impact`, `tests/` | `app.py`, charts, `report`, `explain`, README, demo |
| Shared | `models.py` (agree on it first, then change only via PR), sample data | |
| Swap | Each reviews the other's PRs. Each writes their own README "contribution" line. | |

## Timeline (building period: 13-15 Dec)
**Sat 12 Dec (today): setup and decisions only.**
Create the GitHub repo, add teammate, enable branch protection, create issues from `docs/ISSUES.md`. Agree on `models.py`.

**Sun 13 Dec: core engine + skeleton UI**
- A: schema diff, quality, drift, scoring, with tests
- B: Streamlit upload flow, show findings table and score (use fake findings until A merges)
- End of day: upload two CSVs and see real findings.

**Mon 14 Dec: the differentiator + polish**
- A: impact scanner (`ast`), severity escalation
- B: gauge, drift charts, report export, Gemini explain with fallback
- Evening: full run-through on sample data. Fix only demo-breaking bugs.

**Tue 15 Dec: freeze**
- Early morning: feature freeze. README, screenshots, fresh-clone test, secret check, submit the form.
- 10:00 am NUTECH: demo.

## 3-minute demo script
1. (20s) The problem: a silent data change breaks a model.
2. (60s) Upload v1, v2 and `train.py`. The score drops 98 to about 60.
3. (60s) Open a Critical finding: drift chart, code line, plain-language explanation.
4. (20s) Export the report.
5. (20s) Open source, MIT, how others can contribute.

Keep a screen recording as a backup in case Wi-Fi or the laptop fails.
