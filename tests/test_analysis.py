"""Unit tests for the API analysis orchestration layer."""
from __future__ import annotations

import io
from pathlib import Path

import pytest

from api.analysis import analyze_datasets
from datapulse.loader import DataLoadError
from datapulse.models import Severity
from datapulse.scoring import evaluate_health as real_evaluate_health


class _NamedBytesIO(io.BytesIO):
    def __init__(self, initial_bytes: bytes, name: str):
        super().__init__(initial_bytes)
        self.name = name


@pytest.fixture
def local_explanations(monkeypatch: pytest.MonkeyPatch) -> None:
    def add_explanations(findings):
        for finding in findings:
            finding.explanation = f"Local explanation for {finding.category} finding."
        return findings

    monkeypatch.setattr("api.analysis.explain", add_explanations)


def _csv(content: str, name: str) -> _NamedBytesIO:
    return _NamedBytesIO(content.encode("utf-8"), name)


def test_analyze_datasets_returns_report_and_markdown(local_explanations: None):
    older = _csv("id,age\n1,20\n2,30\n3,40\n", "older.csv")
    newer = _csv("id,age,segment\n1,20,a\n2,,b\n3,40,a\n", "newer.csv")

    result = analyze_datasets(older, newer)

    assert result.report["metadata"]["old_dataset"] == "older.csv"
    assert result.report["metadata"]["new_dataset"] == "newer.csv"
    assert result.report["datasets"]["old"]["row_count"] == 3
    assert result.report["datasets"]["new"]["row_count"] == 3
    assert result.report["findings"]["schema"]
    assert result.report["findings"]["quality"]
    assert all(
        finding["explanation"]
        for category in ("schema", "quality", "drift")
        for finding in result.report["findings"][category]
    )
    assert result.report["health"]["score"] == result.report["summary"]["health_score"]
    assert "# DataPulse Dataset Health & Change-Impact Report" in result.markdown_report
    assert "Local explanation for" in result.markdown_report
    assert result.report["code_impact"]["analyzed"] is False


def test_code_impact_is_applied_before_health_scoring(
    monkeypatch: pytest.MonkeyPatch,
    local_explanations: None,
    tmp_path: Path,
):
    older_rows = ["id,age"] + [f"{index},{index + 20}" for index in range(100)]
    newer_rows = ["id,age"] + [
        f"{index}," if index <= 5 else f"{index},{index + 20}"
        for index in range(1, 101)
    ]
    older = _csv("\n".join(older_rows), "older.csv")
    newer = _csv("\n".join(newer_rows), "newer.csv")
    marker = tmp_path / "must_not_execute.txt"
    code = _NamedBytesIO(
        (
            "from pathlib import Path\n"
            f"Path({str(marker)!r}).write_text('executed')\n"
            "df = load_csv('newer.csv')\n"
            "selected = df['age']\n"
        ).encode("utf-8"),
        "consumer.py",
    )
    original_evaluate_health = real_evaluate_health
    scoring_observations: list[bool] = []

    def assert_impact_is_present(findings):
        has_code_references = any(finding.code_refs for finding in findings)
        scoring_observations.append(has_code_references)
        assert has_code_references
        return original_evaluate_health(findings)

    monkeypatch.setattr("api.analysis.evaluate_health", assert_impact_is_present)

    result = analyze_datasets(older, newer, code)

    assert scoring_observations == [True]
    assert not marker.exists()
    assert result.report["metadata"]["code_sources"] == ["consumer.py"]
    assert result.report["code_impact"]["total_references"] >= 1
    age_quality_finding = next(
        finding
        for finding in result.report["findings"]["quality"]
        if finding["column"] == "age"
    )
    assert age_quality_finding["severity"] == Severity.CRITICAL.value
    assert age_quality_finding["code_refs"]


def test_invalid_csv_is_reported_as_loader_validation_error(local_explanations: None):
    with pytest.raises(DataLoadError, match="No CSV file"):
        analyze_datasets(None, _csv("id\n1\n", "newer.csv"))


def test_unsupported_code_file_is_reported_as_loader_validation_error(
    local_explanations: None,
):
    older = _csv("id\n1\n", "older.csv")
    newer = _csv("id\n2\n", "newer.csv")
    code = _NamedBytesIO(b"print('not executed')", "consumer.txt")

    with pytest.raises(DataLoadError, match="Unsupported code file type"):
        analyze_datasets(older, newer, code)
