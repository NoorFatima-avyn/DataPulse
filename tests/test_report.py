"""Unit tests for datapulse.report."""
from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from datapulse.drift import detect_drift
from datapulse.impact import trace_impact
from datapulse.loader import load_code_details, load_csv
from datapulse.models import CodeReference, Finding, Severity
from datapulse.profiler import profile_dataframe
from datapulse.quality import compare_quality
from datapulse.report import (
    build_report,
    generate_json_report,
    generate_markdown_report,
    to_json,
    to_markdown,
)
from datapulse.schema_diff import compare_schema
from datapulse.scoring import evaluate_health

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def test_json_and_markdown_end_to_end_with_sample_datasets():
    v1 = load_csv(SAMPLE_DIR / "customers_v1.csv")
    v2 = load_csv(SAMPLE_DIR / "customers_v2.csv")
    p1 = profile_dataframe(v1)
    p2 = profile_dataframe(v2)
    code = load_code_details(SAMPLE_DIR / "train.py")

    findings = compare_schema(v1, v2) + compare_quality(v1, v2) + detect_drift(v1, v2)
    traced = trace_impact(code, findings)
    score_res = evaluate_health(traced)

    report = build_report(
        traced,
        score_result=score_res,
        old_profile=p1,
        new_profile=p2,
        old_name="customers_v1.csv",
        new_name="customers_v2.csv",
        code_sources=["sample_data/train.py"],
        generated_at="2026-12-13T12:00:00+00:00",
    )

    json_text = generate_json_report(report)
    parsed = json.loads(json_text)

    assert parsed["metadata"]["tool"] == "DataPulse"
    assert parsed["metadata"]["generated_at"] == "2026-12-13T12:00:00+00:00"
    assert parsed["metadata"]["old_dataset"] == "customers_v1.csv"
    assert parsed["metadata"]["new_dataset"] == "customers_v2.csv"
    assert parsed["metadata"]["code_sources"] == ["train.py"]
    assert parsed["summary"]["health_score"] == score_res.score
    assert parsed["summary"]["overall_status"] == score_res.status
    health = parsed["health"]
    assert health["score"] == score_res.score
    assert health["score_overridden"] is False
    assert health["scoring_rules"]["starting_score"] == 100
    assert health["scoring_rules"]["weights_by_severity"] == {
        "critical": 15,
        "warning": 5,
        "info": 1,
    }
    assert health["scoring_rules"]["caps_by_severity"] == {
        "critical": 100,
        "warning": 35,
        "info": 10,
    }
    assert len(health["finding_contributions"]) == score_res.total_findings
    assert sum(health["deductions_by_category"].values()) == pytest.approx(
        sum(health["deductions_by_severity"].values())
    )
    assert (
        health["score"]
        == health["scoring_rules"]["starting_score"]
        - sum(health["deductions_by_severity"].values())
    )
    assert parsed["datasets"]["comparison"]["row_count_delta"] == 30
    assert len(parsed["findings"]["schema"]) == 4
    assert len(parsed["findings"]["quality"]) == 3
    assert len(parsed["findings"]["drift"]) == 2
    assert parsed["code_impact"]["analyzed"] is True
    assert "monthly_income" in parsed["code_impact"]["affected_columns"]
    assert parsed["code_impact"]["total_references"] >= 5

    md_text = generate_markdown_report(report)
    for heading in (
        "# DataPulse Dataset Health & Change-Impact Report",
        "## Executive Summary",
        "## Health Score & Severity Breakdown",
        "## Dataset Comparison Overview",
        "## Schema Changes",
        "## Data Quality Findings",
        "## Drift Findings",
        "## Code Impact Analysis",
        "## Recommended Actions",
    ):
        assert heading in md_text

    assert f"**{score_res.score} / 100**" in md_text
    assert "monthly_income" in md_text
    assert "Line 6:" in md_text


def test_empty_findings_and_missing_optional_sections():
    ts = "2026-12-13T00:00:00+00:00"
    empty_score = evaluate_health([])
    json_text = to_json([], empty_score, generated_at=ts)
    parsed = json.loads(json_text)

    assert parsed["summary"]["health_score"] == 100
    assert parsed["summary"]["overall_status"] == "Healthy"
    assert parsed["summary"]["total_findings"] == 0
    assert parsed["datasets"]["old"] is None
    assert parsed["datasets"]["new"] is None
    assert parsed["datasets"]["comparison"] is None
    assert parsed["code_impact"]["analyzed"] is False
    assert parsed["code_impact"]["impacts"] == []

    md_text = to_markdown([], empty_score, generated_at=ts)
    assert "**100 / 100** (`Healthy`)" in md_text
    assert "- **Starting Score:** 100 / 100" in md_text
    assert "- **Total Deductions:** 0" in md_text
    assert "No findings contributed; no score deductions were applied." in md_text
    assert "Dataset profiles were not provided" in md_text
    assert "No schema changes detected." in md_text
    assert "No data quality changes detected." in md_text
    assert "No statistically significant distribution drift detected." in md_text
    assert "No downstream code was analyzed." in md_text
    assert "No remediation required" in md_text


def test_single_side_profile_and_integer_score_override():
    df = pd.DataFrame({"a": [1, 2, 3]})
    profile = profile_dataframe(df)
    finding = Finding("schema", Severity.INFO, "Added col | extra", "Added col", column="b")

    md = generate_markdown_report([finding], score_result=88, old_profile=profile)
    assert "**88 / 100** (`Needs Attention`)" in md
    parsed = json.loads(generate_json_report([finding], score_result=88))
    assert parsed["health"]["score_overridden"] is True
    assert "manually overridden" in md
    assert "| Severity | Count | Score Deduction |" not in md
    assert "Only Old dataset profile provided" in md
    # Pipe character in title is escaped so Markdown table remains valid.
    assert "Added col \\| extra" in md


def test_finding_explanation_is_in_markdown_and_json():
    explanation = "Check the upstream process | then validate the changed data."
    recommended_action = "Check the source data before using this field."
    finding = Finding(
        "quality",
        Severity.WARNING,
        "Missing values increased",
        "Missing rate changed.",
        column="age",
        explanation=explanation,
        recommended_action=recommended_action,
    )

    parsed = json.loads(generate_json_report([finding]))
    assert parsed["findings"]["quality"][0]["explanation"] == explanation
    assert parsed["findings"]["quality"][0]["recommended_action"] == recommended_action

    markdown = generate_markdown_report([finding])
    assert (
        "| Severity | Column | Finding | Old | New | Technical details | Explanation | "
        "Recommended action |"
    ) in markdown
    assert "Check the upstream process \\| then validate the changed data." in markdown
    assert "Check the source data before using this field." in markdown


def test_markdown_metadata_keeps_untrusted_filenames_inside_code_spans():
    filename = "dataset` <img src=x onerror=alert(1)>.csv"
    report = build_report(
        [],
        old_name=filename,
        new_name=filename,
        code_sources=[filename],
        generated_at="2026-12-13T00:00:00+00:00",
    )

    markdown = generate_markdown_report(report)

    assert f"- **Old Dataset:** ``{filename}``" in markdown
    assert f"- **New Dataset:** ``{filename}``" in markdown
    assert f"- **Analyzed Code:** ``{filename}``" in markdown


def test_nan_infinity_and_numpy_pandas_types_serialized_safely():
    finding = Finding(
        category="drift",
        severity=Severity.WARNING,
        column="metric",
        title="Extreme metric values",
        detail="Contains non-finite values.",
        old_value={
            "mean": float("nan"),
            "max": np.inf,
            "min": -np.inf,
            "count": np.int64(10),
            "flag": np.bool_(True),
            "ts": pd.NaT,
            "na": pd.NA,
            "arr": np.array([1.0, np.nan]),
        },
        new_value=float("inf"),
        code_refs=[CodeReference(line=12, snippet='df["metric"]')],
    )

    json_str = generate_json_report([finding], generated_at="2026-12-13T10:00:00+00:00")
    assert "NaN" not in json_str
    assert "Infinity" not in json_str

    parsed = json.loads(json_str)
    old_val = parsed["findings"]["drift"][0]["old_value"]
    assert old_val["mean"] is None
    assert old_val["max"] is None
    assert old_val["min"] is None
    assert old_val["count"] == 10
    assert old_val["flag"] is True
    assert old_val["ts"] is None
    assert old_val["na"] is None
    assert old_val["arr"] == [1.0, None]
    assert parsed["findings"]["drift"][0]["new_value"] is None


def test_deterministic_timestamp_and_never_leaks_env_or_secrets(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "SUPER_SECRET_TEST_KEY_12345")
    dt = datetime(2026, 12, 13, 12, 30, 0, tzinfo=timezone.utc)
    findings = [Finding("schema", Severity.CRITICAL, "Removed 'x'", "Removed", column="x")]

    j1 = generate_json_report(findings, generated_at=dt)
    j2 = generate_json_report(findings, generated_at=dt)
    m1 = generate_markdown_report(findings, generated_at=dt)
    m2 = generate_markdown_report(findings, generated_at=dt)

    assert j1 == j2
    assert m1 == m2
    assert "SUPER_SECRET_TEST_KEY_12345" not in j1
    assert "SUPER_SECRET_TEST_KEY_12345" not in m1


def test_input_objects_are_not_modified():
    f_b = Finding("drift", Severity.INFO, "Minor shift", "detail b", column="b")
    f_a = Finding(
        "schema",
        Severity.CRITICAL,
        "Removed",
        "detail a",
        column="a",
        code_refs=[CodeReference(line=4, snippet='df["a"]')],
    )
    findings = [f_b, f_a]
    snapshot = copy.deepcopy(findings)

    _ = build_report(findings, generated_at="2026-12-13T00:00:00+00:00")
    _ = generate_json_report(findings, generated_at="2026-12-13T00:00:00+00:00")
    _ = generate_markdown_report(findings, generated_at="2026-12-13T00:00:00+00:00")

    assert findings == snapshot


def test_rejects_unsafe_arbitrary_objects_and_invalid_inputs():
    class CustomOpaque:
        pass

    bad_finding = Finding(
        category="schema",
        severity=Severity.INFO,
        title="Bad",
        detail="Opaque object",
        old_value=CustomOpaque(),
    )
    with pytest.raises(TypeError, match="Unsupported type"):
        generate_json_report([bad_finding])

    with pytest.raises(TypeError):
        build_report("not-findings")  # type: ignore[arg-type]

    with pytest.raises(TypeError):
        build_report([], old_profile="not-profile")  # type: ignore[arg-type]
