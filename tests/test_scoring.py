"""Unit tests for datapulse.scoring."""
from __future__ import annotations

import pytest

from datapulse.models import Finding, Severity
from datapulse.scoring import (
    MAX_INFO_DEDUCTION,
    MAX_WARNING_DEDUCTION,
    evaluate_health,
    health_score,
)


def test_score_drops_with_severity():
    critical = Finding("schema", Severity.CRITICAL, "Column removed", "x", column="a")
    assert health_score([]) == 100
    assert health_score([critical]) == 85


def test_no_findings():
    result = evaluate_health([])
    assert result.score == 100
    assert result.status == "Healthy"
    assert result.total_findings == 0
    assert result.critical_count == 0
    assert result.warning_count == 0
    assert result.info_count == 0
    assert result.deductions_by_severity == {"critical": 0, "warning": 0, "info": 0}
    assert result.deductions_by_category == {}
    assert result.top_findings == []
    assert result.finding_contributions == []
    assert result.scoring_rules.starting_score == 100
    assert result.scoring_rules.weights_by_severity == {
        "critical": 15,
        "warning": 5,
        "info": 1,
    }
    assert result.scoring_rules.caps_by_severity == {
        "critical": 100,
        "warning": 35,
        "info": 10,
    }
    assert "100/100" in result.explanation


def test_single_finding_by_severity():
    crit = Finding("schema", Severity.CRITICAL, "Column removed", "x", column="a")
    warn = Finding("quality", Severity.WARNING, "Duplicates up", "y", column=None)
    info = Finding("schema", Severity.INFO, "Column added", "z", column="b")

    res_crit = evaluate_health([crit])
    assert res_crit.score == 85
    assert res_crit.status == "Needs Attention"

    res_warn = evaluate_health([warn])
    assert res_warn.score == 95
    assert res_warn.status == "Healthy"

    res_info = evaluate_health([info])
    assert res_info.score == 99
    assert res_info.status == "Healthy"


def test_multiple_and_mixed_severity_findings():
    findings = [
        Finding("schema", Severity.CRITICAL, "Type changed", "a", column="churned"),
        Finding("quality", Severity.WARNING, "Duplicates increased", "b"),
        Finding("drift", Severity.WARNING, "Moderate drift", "c", column="city"),
        Finding("schema", Severity.INFO, "Column added", "d", column="col1"),
        Finding("schema", Severity.INFO, "Column added", "e", column="col2"),
        Finding("quality", Severity.INFO, "Row count increased", "f"),
    ]
    result = evaluate_health(findings)

    # 100 - (15 + 2*5 + 3*1) = 72
    assert result.score == 72
    assert result.status == "Needs Attention"
    assert result.total_findings == 6
    assert result.critical_count == 1
    assert result.warning_count == 2
    assert result.info_count == 3
    assert result.deductions_by_severity == {"critical": 15, "warning": 10, "info": 3}
    assert result.top_findings[0].severity == Severity.CRITICAL
    assert result.to_dict()["score"] == 72


def test_duplicate_findings_are_not_counted_twice():
    f1 = Finding("schema", Severity.CRITICAL, "Column removed: 'age'", "detail 1", column="age")
    f2 = Finding("schema", Severity.CRITICAL, "  column   removed: 'age' ", "detail 2", column="AGE")
    f3 = Finding("quality", Severity.WARNING, "Missing increased", "detail 3", column="age")
    f4 = Finding("quality", Severity.CRITICAL, "Missing increased", "escalated", column="age")

    result = evaluate_health([f1, f2, f3, f4])

    assert result.raw_findings_count == 4
    assert result.total_findings == 2
    assert result.duplicate_findings_ignored == 2
    # Highest severity retained for f3/f4 pair (CRITICAL) -> 2 criticals = -30 -> score 70
    assert result.critical_count == 2
    assert result.warning_count == 0
    assert result.score == 70
    assert "Deduplicated 2" in result.explanation


def test_penalty_caps_prevent_minor_findings_from_hitting_zero():
    many_infos = [
        Finding("schema", Severity.INFO, f"Column added {i}", "info", column=f"c{i}")
        for i in range(25)
    ]
    res_infos = evaluate_health(many_infos)
    assert res_infos.deductions_by_severity["info"] == MAX_INFO_DEDUCTION
    assert res_infos.score == 100 - MAX_INFO_DEDUCTION
    assert res_infos.score == 90
    assert "Penalty caps applied" in res_infos.explanation

    many_warnings = [
        Finding("quality", Severity.WARNING, f"Warning {i}", "warn", column=f"w{i}")
        for i in range(12)
    ]
    res_warnings = evaluate_health(many_warnings)
    assert res_warnings.deductions_by_severity["warning"] == MAX_WARNING_DEDUCTION
    assert res_warnings.score == 100 - MAX_WARNING_DEDUCTION
    assert res_warnings.score == 65
    assert res_warnings.status == "Degraded"


def test_score_boundaries_and_status_bands():
    # 7 criticals -> 105 raw deduction, clamped to 0.
    many_criticals = [
        Finding("schema", Severity.CRITICAL, f"Critical {i}", "crit", column=f"k{i}")
        for i in range(8)
    ]
    res_zero = evaluate_health(many_criticals)
    assert res_zero.score == 0
    assert res_zero.status == "Critical"

    # 3 criticals -> 100 - 45 = 55 -> Degraded
    three_crits = many_criticals[:3]
    res_degraded = evaluate_health(three_crits)
    assert res_degraded.score == 55
    assert res_degraded.status == "Degraded"


def test_category_breakdown():
    findings = [
        Finding("schema", Severity.CRITICAL, "Removed col", "x", column="a"),
        Finding("quality", Severity.WARNING, "Dups up", "y"),
        Finding("drift", Severity.CRITICAL, "Major drift", "z", column="b"),
        Finding("drift", Severity.INFO, "Rare cat", "w", column="c"),
    ]
    result = evaluate_health(findings)
    assert result.deductions_by_category == {
        "drift": 16.0,
        "quality": 5.0,
        "schema": 15.0,
    }
    assert sum(result.deductions_by_category.values()) == pytest.approx(100 - result.score)


def test_capped_category_deductions_reconcile_to_final_score():
    findings = [
        Finding("alpha", Severity.WARNING, f"Warning {index}", "detail")
        for index in range(3)
    ] + [
        Finding("beta", Severity.WARNING, f"Warning {index}", "detail")
        for index in range(3, 6)
    ] + [
        Finding("gamma", Severity.WARNING, f"Warning {index}", "detail")
        for index in range(6, 8)
    ]

    result = evaluate_health(findings)

    assert result.deductions_by_severity["warning"] == 35
    assert result.deductions_by_category == {
        "alpha": 13.13,
        "beta": 13.12,
        "gamma": 8.75,
    }
    assert sum(result.deductions_by_category.values()) == pytest.approx(35)
    assert result.score == 65


def test_finding_contributions_match_deduplicated_findings_and_actions():
    finding = Finding(
        "quality",
        Severity.WARNING,
        "Missing values increased",
        "More blanks",
        recommended_action="Check the source data.",
    )
    duplicate = Finding(
        "quality",
        Severity.WARNING,
        "Missing values increased",
        "Different detail",
        recommended_action="Different action.",
    )

    result = evaluate_health([finding, duplicate])

    assert result.total_findings == 1
    assert len(result.finding_contributions) == 1
    assert result.finding_contributions[0].title == finding.title
    assert result.finding_contributions[0].severity == Severity.WARNING
    assert result.finding_contributions[0].recommended_action == "Check the source data."


def test_deterministic_regardless_of_input_order():
    findings = [
        Finding("schema", Severity.INFO, "Added b", "1", column="b"),
        Finding("drift", Severity.CRITICAL, "Drift c", "2", column="c"),
        Finding("quality", Severity.WARNING, "Warn a", "3", column="a"),
        Finding("schema", Severity.CRITICAL, "Removed d", "4", column="d"),
    ]
    res_a = evaluate_health(findings)
    res_b = evaluate_health(list(reversed(findings)))

    assert res_a.score == res_b.score
    assert res_a.status == res_b.status
    assert res_a.deductions_by_severity == res_b.deductions_by_severity
    assert res_a.deductions_by_category == res_b.deductions_by_category
    assert res_a.top_findings == res_b.top_findings


def test_invalid_inputs():
    with pytest.raises(TypeError):
        evaluate_health(None)  # type: ignore[arg-type]

    with pytest.raises(TypeError):
        evaluate_health("not-findings")  # type: ignore[arg-type]

    with pytest.raises(TypeError):
        evaluate_health([123])  # type: ignore[list-item]

    with pytest.raises(ValueError):
        evaluate_health([], top_n=0)

    bad_finding = Finding("schema", "unknown", "Title", "Detail")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        evaluate_health([bad_finding])
