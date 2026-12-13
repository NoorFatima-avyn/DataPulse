"""Compose the existing DataPulse engine into a complete dataset analysis."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from datapulse.drift import detect_drift
from datapulse.explain import explain
from datapulse.impact import trace_impact
from datapulse.loader import MAX_CSV_CELLS, MAX_CSV_ROWS, load_code_details, load_csv
from datapulse.profiler import profile_dataframe
from datapulse.quality import compare_quality
from datapulse.report import build_report, generate_markdown_report
from datapulse.schema_diff import compare_schema
from datapulse.scoring import HealthScoreResult, evaluate_health


@dataclass(frozen=True)
class AnalysisResult:
    """Structured report and Markdown rendering from one analysis run."""

    report: dict[str, Any]
    markdown_report: str


def _source_name(source: Any, default: str) -> str:
    if isinstance(source, (str, Path)):
        return Path(source).name

    name = getattr(source, "name", None)
    if isinstance(name, (str, Path)) and str(name).strip():
        return Path(name).name
    return default


def analyze_datasets(
    older_csv: Any,
    newer_csv: Any,
    code_file: Any | None = None,
    *,
    max_csv_rows: int = MAX_CSV_ROWS,
    max_csv_cells: int = MAX_CSV_CELLS,
) -> AnalysisResult:
    """Load, compare, score, explain, and report on two CSV dataset versions.

    Inputs may be paths or file-like objects supported by the existing loaders.
    Loader validation errors and other engine errors are allowed to propagate to
    the caller so an API layer can map them to appropriate HTTP responses.
    """
    older_name = _source_name(older_csv, "older_dataset.csv")
    newer_name = _source_name(newer_csv, "newer_dataset.csv")

    older_dataframe = load_csv(
        older_csv,
        max_rows=max_csv_rows,
        max_cells=max_csv_cells,
    )
    newer_dataframe = load_csv(
        newer_csv,
        max_rows=max_csv_rows,
        max_cells=max_csv_cells,
    )

    older_profile = profile_dataframe(older_dataframe)
    newer_profile = profile_dataframe(newer_dataframe)

    findings = (
        compare_schema(older_dataframe, newer_dataframe)
        + compare_quality(older_dataframe, newer_dataframe)
        + detect_drift(older_dataframe, newer_dataframe)
    )

    code_sources: list[str] = []
    if code_file is not None:
        loaded_code = load_code_details(code_file)
        code_name = loaded_code.filename or _source_name(
            code_file,
            f"uploaded_code.{loaded_code.file_type}",
        )
        findings = trace_impact(loaded_code, findings, source_name=code_name)
        code_sources.append(code_name)

    findings = explain(findings)
    score_result: HealthScoreResult = evaluate_health(findings)
    report = build_report(
        findings,
        score_result=score_result,
        old_profile=older_profile,
        new_profile=newer_profile,
        old_name=older_name,
        new_name=newer_name,
        code_sources=code_sources,
    )
    markdown_report = generate_markdown_report(report)

    return AnalysisResult(report=report, markdown_report=markdown_report)
