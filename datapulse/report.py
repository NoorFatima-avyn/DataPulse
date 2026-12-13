"""JSON and Markdown report generation for DataPulse analysis results."""
from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import fields, is_dataclass
from datetime import date, datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import __version__
from .models import CodeReference, Finding, Severity
from .profiler import DatasetProfile
from .scoring import HealthScoreResult, evaluate_health

_SEVERITY_ORDER: dict[Severity, int] = {
    Severity.CRITICAL: 0,
    Severity.WARNING: 1,
    Severity.INFO: 2,
}


def _sanitize_json(value: Any) -> Any:
    """Convert dataclasses, Enums, NumPy/pandas types, and non-finite floats safely."""
    if value is None or isinstance(value, (bool, str, int)):
        if isinstance(value, bool):
            return value
        if isinstance(value, int):
            return int(value)
        return value

    if isinstance(value, np.bool_):
        return bool(value)

    if isinstance(value, np.integer):
        return int(value)

    if isinstance(value, (float, np.floating)):
        numeric = float(value)
        return numeric if math.isfinite(numeric) else None

    if isinstance(value, Enum):
        return _sanitize_json(value.value)

    if value is pd.NaT or isinstance(value, pd.Timestamp):
        return None if pd.isna(value) else value.isoformat()

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, Path):
        return str(value)

    if isinstance(value, np.ndarray):
        return [_sanitize_json(item) for item in value.tolist()]

    if isinstance(value, (pd.Series, pd.Index)):
        return [_sanitize_json(item) for item in value.tolist()]

    if isinstance(value, pd.DataFrame):
        return [_sanitize_json(row) for row in value.to_dict(orient="records")]

    if is_dataclass(value) and not isinstance(value, type):
        return {
            field_info.name: _sanitize_json(getattr(value, field_info.name))
            for field_info in fields(value)
        }

    if isinstance(value, Mapping):
        return {str(k): _sanitize_json(v) for k, v in value.items()}

    if isinstance(value, (list, tuple)):
        return [_sanitize_json(item) for item in value]

    if isinstance(value, (set, frozenset)):
        sanitized = [_sanitize_json(item) for item in value]
        return sorted(sanitized, key=lambda x: str(x))

    # Handle pandas NA / NaT scalar singletons safely after container checks.
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    raise TypeError(f"Unsupported type for JSON report serialization: {type(value).__name__}")


def _normalize_timestamp(generated_at: datetime | str | None) -> str:
    """Return an ISO-8601 timestamp string, deterministic when supplied."""
    if generated_at is None:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    if isinstance(generated_at, datetime):
        dt = (
            generated_at.replace(tzinfo=timezone.utc)
            if generated_at.tzinfo is None
            else generated_at
        )
        return dt.isoformat(timespec="seconds")
    if isinstance(generated_at, str):
        cleaned = generated_at.strip()
        if not cleaned:
            raise ValueError("generated_at string cannot be empty.")
        return cleaned
    raise TypeError(f"generated_at must be datetime, str, or None; got {type(generated_at).__name__}.")


def _normalize_findings(findings: Iterable[Finding]) -> list[Finding]:
    """Validate and copy findings list without mutating caller inputs."""
    if findings is None or isinstance(findings, (str, bytes, Mapping)):
        raise TypeError("findings must be an iterable of Finding objects.")

    items = list(findings)
    for item in items:
        if not isinstance(item, Finding):
            raise TypeError(f"Expected Finding instances, got {type(item).__name__}.")
    return items


def _sort_findings(findings: Sequence[Finding]) -> list[Finding]:
    """Order findings deterministically by severity, code impact, column, and title."""
    return sorted(
        findings,
        key=lambda f: (
            _SEVERITY_ORDER.get(f.severity, 99),
            0 if f.code_refs else 1,
            str(f.category).lower(),
            str(f.column or "").lower(),
            str(f.title).lower(),
        ),
    )


def _status_for_score(score: int) -> str:
    """Derive health status label from a numeric 0-100 score."""
    if score >= 90:
        return "Healthy"
    if score >= 70:
        return "Needs Attention"
    if score >= 40:
        return "Degraded"
    return "Critical"


def _resolve_health(
    findings: Sequence[Finding],
    score_result: HealthScoreResult | int | None,
) -> dict[str, Any]:
    """Build sanitized health breakdown dictionary from findings or provided score."""
    computed = evaluate_health(findings)
    if score_result is None:
        return _sanitize_json(computed)

    if isinstance(score_result, HealthScoreResult):
        return _sanitize_json(score_result)

    if isinstance(score_result, int) and not isinstance(score_result, bool):
        clamped = max(0, min(100, int(score_result)))
        data = _sanitize_json(computed)
        data["score"] = clamped
        data["status"] = _status_for_score(clamped)
        data["score_overridden"] = True
        data["explanation"] = (
            f"Score manually overridden to {clamped}/100; computed finding deductions "
            "do not determine this score."
        )
        return data

    raise TypeError(
        "score_result must be HealthScoreResult, int, or None; "
        f"got {type(score_result).__name__}."
    )


def _serialize_finding(finding: Finding) -> dict[str, Any]:
    """Serialize a Finding object safely for JSON output."""
    severity_val = (
        finding.severity.value if isinstance(finding.severity, Severity) else str(finding.severity)
    )
    return {
        "category": str(finding.category),
        "severity": severity_val,
        "column": finding.column,
        "title": finding.title,
        "detail": finding.detail,
        "old_value": _sanitize_json(finding.old_value),
        "new_value": _sanitize_json(finding.new_value),
        "code_refs": [
            {"line": int(ref.line), "snippet": str(ref.snippet)}
            for ref in finding.code_refs
            if isinstance(ref, CodeReference)
        ],
        "explanation": finding.explanation,
        "recommended_action": finding.recommended_action,
    }


def _build_dataset_comparison(
    old_profile: DatasetProfile | None,
    new_profile: DatasetProfile | None,
) -> dict[str, Any] | None:
    """Compute high-level profile comparison deltas when both profiles are available."""
    if old_profile is None or new_profile is None:
        return None
    return {
        "row_count_old": old_profile.row_count,
        "row_count_new": new_profile.row_count,
        "row_count_delta": new_profile.row_count - old_profile.row_count,
        "column_count_old": old_profile.column_count,
        "column_count_new": new_profile.column_count,
        "column_count_delta": new_profile.column_count - old_profile.column_count,
        "duplicate_rows_old": old_profile.duplicate_row_count,
        "duplicate_rows_new": new_profile.duplicate_row_count,
        "duplicate_rows_delta": new_profile.duplicate_row_count - old_profile.duplicate_row_count,
        "missing_cells_old": old_profile.total_missing_count,
        "missing_cells_new": new_profile.total_missing_count,
        "missing_cells_delta": new_profile.total_missing_count - old_profile.total_missing_count,
        "memory_bytes_old": old_profile.memory_bytes,
        "memory_bytes_new": new_profile.memory_bytes,
    }


def _recommended_actions(findings: Sequence[Finding]) -> list[str]:
    """Generate prioritized, findings-grounded recommended actions."""
    if not findings:
        return [
            "No remediation required: no schema, data quality, or statistical drift issues were detected."
        ]

    actions: list[str] = []
    seen: set[str] = set()

    def _add(msg: str) -> None:
        if msg not in seen:
            seen.add(msg)
            actions.append(msg)

    for finding in _sort_findings(findings):
        col = finding.column
        title_lower = finding.title.lower()

        if finding.code_refs and col:
            first_line = finding.code_refs[0].line
            if "rename" in title_lower or "removed" in title_lower:
                _add(
                    f"Update downstream code referencing '{col}' (starting at line {first_line}) "
                    f"to match the updated dataset schema ({finding.old_value} -> {finding.new_value})."
                )
            elif "type" in title_lower:
                _add(
                    f"Adjust parsing or type handling for '{col}' (referenced at line {first_line}) "
                    f"following dtype change {finding.old_value} -> {finding.new_value}."
                )
            else:
                _add(
                    f"Verify downstream pipeline assumptions for '{col}' (referenced at line {first_line}): "
                    f"{finding.title}."
                )
            continue

        if finding.category == "schema" and finding.severity == Severity.CRITICAL:
            _add(f"Audit schema change ({finding.title}) against downstream consumers.")
        elif finding.category == "quality" and finding.severity in (Severity.CRITICAL, Severity.WARNING):
            if col:
                _add(f"Investigate data quality degradation in '{col}': {finding.title}.")
            else:
                _add(f"Review dataset-level quality issue: {finding.title}.")
        elif finding.category == "drift" and finding.severity in (Severity.CRITICAL, Severity.WARNING):
            if col:
                _add(
                    f"Inspect distribution shift in '{col}' and evaluate model/threshold recalibration."
                )

    if not actions:
        _add("Review informational changes above; no critical or warning actions are required.")

    return actions[:8]


def _build_headline(
    score: int,
    status: str,
    critical_count: int,
    warning_count: int,
    info_count: int,
    impacted_count: int,
) -> str:
    """Create a concise one-sentence executive summary."""
    total = critical_count + warning_count + info_count
    if total == 0:
        return f"Dataset health is {score}/100 ({status}) with no issues detected."
    impact_clause = (
        f" {impacted_count} finding(s) directly impact uploaded code."
        if impacted_count > 0
        else ""
    )
    return (
        f"Dataset health is {score}/100 ({status}) across {total} finding(s) "
        f"({critical_count} critical, {warning_count} warning, {info_count} info).{impact_clause}"
    )


def build_report(
    findings: Iterable[Finding],
    *,
    score_result: HealthScoreResult | int | None = None,
    old_profile: DatasetProfile | None = None,
    new_profile: DatasetProfile | None = None,
    old_name: str = "old_dataset",
    new_name: str = "new_dataset",
    code_sources: Sequence[str] | None = None,
    generated_at: datetime | str | None = None,
) -> dict[str, Any]:
    """Assemble a structured, JSON-serializable DataPulse analysis report dictionary."""
    finding_list = _normalize_findings(findings)
    sorted_findings = _sort_findings(finding_list)
    health = _resolve_health(sorted_findings, score_result)

    if old_profile is not None and not isinstance(old_profile, DatasetProfile):
        raise TypeError("old_profile must be a DatasetProfile or None.")
    if new_profile is not None and not isinstance(new_profile, DatasetProfile):
        raise TypeError("new_profile must be a DatasetProfile or None.")

    safe_code_sources = [Path(str(src)).name for src in code_sources] if code_sources else []

    grouped: dict[str, list[dict[str, Any]]] = {
        "schema": [],
        "quality": [],
        "drift": [],
        "other": [],
    }
    impact_entries: list[dict[str, Any]] = []
    impacted_columns: set[str] = set()
    total_code_refs = 0

    for finding in sorted_findings:
        serialized = _serialize_finding(finding)
        bucket = finding.category if finding.category in {"schema", "quality", "drift"} else "other"
        grouped[bucket].append(serialized)

        if finding.code_refs:
            total_code_refs += len(finding.code_refs)
            if finding.column:
                impacted_columns.add(finding.column)
            impact_entries.append(
                {
                    "column": finding.column,
                    "category": serialized["category"],
                    "severity": serialized["severity"],
                    "title": serialized["title"],
                    "code_refs": serialized["code_refs"],
                }
            )

    recommendations = _recommended_actions(sorted_findings)
    crit = int(health["critical_count"])
    warn = int(health["warning_count"])
    info = int(health["info_count"])
    headline = _build_headline(
        score=int(health["score"]),
        status=str(health["status"]),
        critical_count=crit,
        warning_count=warn,
        info_count=info,
        impacted_count=len(impact_entries),
    )

    report = {
        "metadata": {
            "tool": "DataPulse",
            "version": __version__,
            "report_format_version": "1.0",
            "generated_at": _normalize_timestamp(generated_at),
            "old_dataset": str(old_name),
            "new_dataset": str(new_name),
            "code_sources": safe_code_sources,
        },
        "summary": {
            "health_score": health["score"],
            "overall_status": health["status"],
            "total_findings": health["total_findings"],
            "critical_count": crit,
            "warning_count": warn,
            "info_count": info,
            "affected_code_findings_count": len(impact_entries),
            "total_code_references": total_code_refs,
            "headline": headline,
            "recommended_actions": recommendations,
        },
        "health": health,
        "datasets": {
            "old": _sanitize_json(old_profile) if old_profile is not None else None,
            "new": _sanitize_json(new_profile) if new_profile is not None else None,
            "comparison": _build_dataset_comparison(old_profile, new_profile),
        },
        "findings": grouped,
        "code_impact": {
            "analyzed": bool(safe_code_sources or impact_entries),
            "affected_columns": sorted(impacted_columns),
            "total_references": total_code_refs,
            "impacts": impact_entries,
        },
    }
    return _sanitize_json(report)


def _resolve_report_dict(
    findings_or_report: Iterable[Finding] | Mapping[str, Any],
    *,
    score_result: HealthScoreResult | int | None = None,
    old_profile: DatasetProfile | None = None,
    new_profile: DatasetProfile | None = None,
    old_name: str = "old_dataset",
    new_name: str = "new_dataset",
    code_sources: Sequence[str] | None = None,
    generated_at: datetime | str | None = None,
) -> dict[str, Any]:
    """Accept either a prebuilt report dict or raw findings + optional context."""
    if (
        isinstance(findings_or_report, Mapping)
        and "metadata" in findings_or_report
        and "findings" in findings_or_report
    ):
        return _sanitize_json(findings_or_report)

    return build_report(
        findings_or_report,
        score_result=score_result,
        old_profile=old_profile,
        new_profile=new_profile,
        old_name=old_name,
        new_name=new_name,
        code_sources=code_sources,
        generated_at=generated_at,
    )


def generate_json_report(
    findings_or_report: Iterable[Finding] | Mapping[str, Any],
    *,
    score_result: HealthScoreResult | int | None = None,
    old_profile: DatasetProfile | None = None,
    new_profile: DatasetProfile | None = None,
    old_name: str = "old_dataset",
    new_name: str = "new_dataset",
    code_sources: Sequence[str] | None = None,
    generated_at: datetime | str | None = None,
    indent: int = 2,
) -> str:
    """Serialize a DataPulse report dictionary or findings into strict RFC-8259 JSON."""
    report = _resolve_report_dict(
        findings_or_report,
        score_result=score_result,
        old_profile=old_profile,
        new_profile=new_profile,
        old_name=old_name,
        new_name=new_name,
        code_sources=code_sources,
        generated_at=generated_at,
    )
    return json.dumps(report, indent=indent, allow_nan=False)


def _md_escape(text: Any) -> str:
    """Escape pipe characters and newlines for safe Markdown table cells."""
    if text is None:
        return "-"
    return str(text).replace("\r\n", " ").replace("\n", " ").replace("|", "\\|")


def _md_code(text: Any) -> str:
    """Keep untrusted text inside a Markdown code span, including embedded backticks."""
    cleaned = str(text).replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    longest_backtick_run = max(
        (len(run) for run in re.findall(r"`+", cleaned)),
        default=0,
    )
    delimiter = "`" * (longest_backtick_run + 1)
    return f"{delimiter}{cleaned}{delimiter}"


def _format_value(value: Any) -> str:
    """Format old/new values concisely for Markdown rendering."""
    if value is None:
        return "-"
    if isinstance(value, Mapping):
        parts = [f"{k}={v}" for k, v in value.items()]
        return ", ".join(parts) if parts else "-"
    return str(value)


def _render_findings_section(title: str, items: list[dict[str, Any]], empty_msg: str) -> list[str]:
    """Render a category findings section in Markdown."""
    lines = [f"## {title}", ""]
    if not items:
        lines.append(empty_msg)
        lines.append("")
        return lines

    lines.extend(
        [
            (
                "| Severity | Column | Finding | Old | New | Technical details | "
                "Explanation | Recommended action |"
            ),
            "|---|---|---|---|---|---|---|---|",
        ]
    )
    for item in items:
        sev = str(item.get("severity", "")).upper()
        col = item.get("column") or "*(dataset)*"
        finding_title = _md_escape(item.get("title", ""))
        old_val = _md_escape(_format_value(item.get("old_value")))
        new_val = _md_escape(_format_value(item.get("new_value")))
        detail = _md_escape(item.get("detail", ""))
        explanation = _md_escape(item.get("explanation") or "")
        recommended_action = _md_escape(item.get("recommended_action") or "")
        lines.append(
            f"| {sev} | {_md_escape(col)} | {finding_title} | {old_val} | {new_val} "
            f"| {detail} | {explanation} | {recommended_action} |"
        )
    lines.append("")
    return lines


def generate_markdown_report(
    findings_or_report: Iterable[Finding] | Mapping[str, Any],
    *,
    score_result: HealthScoreResult | int | None = None,
    old_profile: DatasetProfile | None = None,
    new_profile: DatasetProfile | None = None,
    old_name: str = "old_dataset",
    new_name: str = "new_dataset",
    code_sources: Sequence[str] | None = None,
    generated_at: datetime | str | None = None,
) -> str:
    """Render a human-readable Markdown report from a report dict or findings."""
    report = _resolve_report_dict(
        findings_or_report,
        score_result=score_result,
        old_profile=old_profile,
        new_profile=new_profile,
        old_name=old_name,
        new_name=new_name,
        code_sources=code_sources,
        generated_at=generated_at,
    )

    meta = report["metadata"]
    summary = report["summary"]
    health = report["health"]
    datasets = report["datasets"]
    grouped = report["findings"]
    code_impact = report["code_impact"]

    lines: list[str] = [
        "# DataPulse Dataset Health & Change-Impact Report",
        "",
        f"- **Generated:** {meta['generated_at']}",
        f"- **Old Dataset:** {_md_code(meta['old_dataset'])}",
        f"- **New Dataset:** {_md_code(meta['new_dataset'])}",
    ]
    if meta["code_sources"]:
        sources_fmt = ", ".join(_md_code(name) for name in meta["code_sources"])
        lines.append(f"- **Analyzed Code:** {sources_fmt}")

    ded_sev = health["deductions_by_severity"]
    lines.extend(
        [
            "",
            "## Executive Summary",
            "",
            summary["headline"],
            "",
            "## Health Score & Severity Breakdown",
            "",
            f"- **Health Score:** **{health['score']} / 100** (`{health['status']}`)",
            f"- **Explanation:** {health['explanation']}",
        ]
    )

    if health.get("score_overridden"):
        lines.extend(
            [
                "",
                "The score was manually overridden; computed deductions and scoring rules "
                "are not used to derive this score.",
                "",
            ]
        )
    else:
        rules = health["scoring_rules"]
        total_deduction = sum(ded_sev.values())
        lines.extend(
            [
                f"- **Starting Score:** {rules['starting_score']} / 100",
                f"- **Total Deductions:** {total_deduction}",
                f"- **Score Formula:** `{rules['formula']}`",
                "",
                "| Severity | Count | Score Deduction |",
                "|---|---:|---:|",
                f"| Critical | {health['critical_count']} | -{ded_sev.get('critical', 0)} |",
                f"| Warning | {health['warning_count']} | -{ded_sev.get('warning', 0)} |",
                f"| Informational | {health['info_count']} | -{ded_sev.get('info', 0)} |",
                "",
                "| Category | Score Deduction |",
                "|---|---:|",
            ]
        )
        ded_by_cat = health.get("deductions_by_category") or {}
        if ded_by_cat:
            for cat, pts in ded_by_cat.items():
                lines.append(f"| {cat} | -{pts:.2f} |")
        else:
            lines.append("| No findings | 0 |")

        lines.extend(
            [
                "",
                "| Severity | Points per finding | Maximum deduction |",
                "|---|---:|---:|",
            ]
        )
        weights = rules["weights_by_severity"]
        caps = rules["caps_by_severity"]
        for severity in ("critical", "warning", "info"):
            lines.append(
                f"| {severity.capitalize()} | {weights[severity]} | {caps[severity]} |"
            )

        thresholds = rules["status_thresholds"]
        attention_max = thresholds["healthy_min"] - 1
        degraded_max = thresholds["needs_attention_min"] - 1
        critical_max = thresholds["degraded_min"] - 1
        lines.extend(
            [
                "",
                "| Status | Score range |",
                "|---|---:|",
                f"| Healthy | {thresholds['healthy_min']}–100 |",
                f"| Needs Attention | {thresholds['needs_attention_min']}–{attention_max} |",
                f"| Degraded | {thresholds['degraded_min']}–{degraded_max} |",
                f"| Critical | 0–{critical_max} |",
                "",
                "### Findings contributing to the score",
                "",
            ]
        )

        contributors = health.get("finding_contributions") or []
        if not contributors:
            lines.append("No findings contributed; no score deductions were applied.")
        else:
            for contribution in contributors:
                severity = str(contribution["severity"]).upper()
                category = str(contribution["category"])
                title = _md_escape(contribution["title"])
                action = contribution.get("recommended_action")
                action_text = (
                    f" Recommended action: {_md_escape(action)}"
                    if isinstance(action, str) and action.strip()
                    else ""
                )
                lines.append(f"- [{severity} · {category}] {title}.{action_text}")
        lines.append("")

    lines.extend(["## Dataset Comparison Overview", ""])
    comp = datasets.get("comparison")
    if comp is not None:
        lines.extend(
            [
                "| Metric | Old Dataset | New Dataset | Delta |",
                "|---|---:|---:|---:|",
                (
                    f"| Rows | {comp['row_count_old']} | {comp['row_count_new']} "
                    f"| {comp['row_count_delta']:+d} |"
                ),
                (
                    f"| Columns | {comp['column_count_old']} | {comp['column_count_new']} "
                    f"| {comp['column_count_delta']:+d} |"
                ),
                (
                    f"| Duplicate Rows | {comp['duplicate_rows_old']} "
                    f"| {comp['duplicate_rows_new']} | {comp['duplicate_rows_delta']:+d} |"
                ),
                (
                    f"| Missing Cells | {comp['missing_cells_old']} "
                    f"| {comp['missing_cells_new']} | {comp['missing_cells_delta']:+d} |"
                ),
                "",
            ]
        )
    elif datasets.get("old") is not None or datasets.get("new") is not None:
        side = "Old" if datasets.get("old") is not None else "New"
        prof = datasets.get("old") or datasets.get("new")
        lines.append(
            f"Only {side} dataset profile provided: {prof['row_count']} rows, "
            f"{prof['column_count']} columns, {prof['duplicate_row_count']} duplicate rows, "
            f"{prof['total_missing_count']} missing cells."
        )
        lines.append("")
    else:
        lines.append("Dataset profiles were not provided for this report.")
        lines.append("")

    lines.extend(
        _render_findings_section(
            "Schema Changes",
            grouped.get("schema", []),
            "No schema changes detected.",
        )
    )
    lines.extend(
        _render_findings_section(
            "Data Quality Findings",
            grouped.get("quality", []),
            "No data quality changes detected.",
        )
    )
    lines.extend(
        _render_findings_section(
            "Drift Findings",
            grouped.get("drift", []),
            "No statistically significant distribution drift detected.",
        )
    )
    if grouped.get("other"):
        lines.extend(_render_findings_section("Other Findings", grouped["other"], ""))

    lines.extend(["## Code Impact Analysis", ""])
    impacts = code_impact.get("impacts", [])
    if impacts:
        cols = ", ".join(f"`{c}`" for c in code_impact["affected_columns"]) or "*(none)*"
        lines.append(
            f"Detected **{code_impact['total_references']}** code reference(s) across "
            f"affected column(s): {cols}."
        )
        lines.append("")
        for imp in impacts:
            col_label = f"`{imp['column']}`" if imp.get("column") else "*(dataset)*"
            lines.append(f"- **[{imp['severity'].upper()}] {imp['title']}** ({col_label})")
            for ref in imp["code_refs"]:
                lines.append(f"  - Line {ref['line']}: `{ref['snippet']}`")
        lines.append("")
    elif code_impact.get("analyzed"):
        lines.append("No downstream code references were affected by the detected findings.")
        lines.append("")
    else:
        lines.append("No downstream code was analyzed.")
        lines.append("")

    lines.extend(["## Recommended Actions", ""])
    for action in summary["recommended_actions"]:
        lines.append(f"- {action}")
    lines.append("")

    return "\n".join(lines)


def to_markdown(
    findings: list[Finding],
    score: int | HealthScoreResult | None = None,
    **kwargs: Any,
) -> str:
    """Generate a Markdown report using the core DataPulse report contract."""
    return generate_markdown_report(findings, score_result=score, **kwargs)


def to_json(
    findings: list[Finding],
    score: int | HealthScoreResult | None = None,
    **kwargs: Any,
) -> str:
    """Generate a JSON report using the core DataPulse report contract."""
    return generate_json_report(findings, score_result=score, **kwargs)
