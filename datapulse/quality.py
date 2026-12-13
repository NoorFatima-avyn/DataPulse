"""Data-quality metrics compared across dataset versions."""
from __future__ import annotations

import pandas as pd

from .models import Finding, Severity
from .profiler import DatasetProfile, profile_dataframe


def _missingness_severity(delta_count: int, delta_pct: float) -> Severity:
    """Assign meaningful severity for missing-value changes."""
    if delta_count < 0 or (delta_count == 0 and delta_pct < 0):
        return Severity.INFO
    if delta_pct > 10.0:
        return Severity.CRITICAL
    if delta_pct >= 2.0:
        return Severity.WARNING
    return Severity.INFO


def _duplicate_severity(delta_count: int, delta_pct: float) -> Severity:
    """Assign severity for duplicate-row count/rate changes."""
    if delta_count < 0 or (delta_count == 0 and delta_pct < 0):
        return Severity.INFO
    if delta_pct > 10.0:
        return Severity.CRITICAL
    if delta_pct >= 1.0 or delta_count >= 5:
        return Severity.WARNING
    return Severity.INFO


def _row_count_severity(old_rows: int, new_rows: int) -> Severity:
    """Assign severity for dataset row-count changes."""
    if old_rows > 0 and new_rows == 0:
        return Severity.CRITICAL
    if old_rows == 0:
        return Severity.INFO
    pct_change = abs((new_rows - old_rows) / old_rows) * 100.0
    if pct_change >= 50.0:
        return Severity.CRITICAL
    if pct_change > 20.0:
        return Severity.WARNING
    return Severity.INFO


def _compare_missing_values(old_profile: DatasetProfile, new_profile: DatasetProfile) -> list[Finding]:
    """Compare per-column missing counts and percentages on shared columns."""
    old_by_name = {}
    for col in old_profile.columns:
        old_by_name.setdefault(col.name, col)

    new_by_name = {}
    for col in new_profile.columns:
        new_by_name.setdefault(col.name, col)

    findings: list[Finding] = []
    for name, old_col in old_by_name.items():
        new_col = new_by_name.get(name)
        if new_col is None:
            continue

        delta_count = new_col.missing_count - old_col.missing_count
        delta_pct = new_col.missing_pct - old_col.missing_pct
        if delta_count == 0 and abs(delta_pct) < 0.01:
            continue

        severity = _missingness_severity(delta_count, delta_pct)
        direction = "increased" if (delta_count > 0 or (delta_count == 0 and delta_pct > 0)) else "decreased"
        findings.append(
            Finding(
                category="quality",
                severity=severity,
                column=name,
                title=f"Missing values {direction} in '{name}'",
                detail=(
                    f"Missing values in '{name}' {direction} from "
                    f"{old_col.missing_count} ({old_col.missing_pct:.2f}%) to "
                    f"{new_col.missing_count} ({new_col.missing_pct:.2f}%), "
                    f"a {delta_pct:+.2f} percentage-point change."
                ),
                old_value={"count": old_col.missing_count, "pct": round(old_col.missing_pct, 2)},
                new_value={"count": new_col.missing_count, "pct": round(new_col.missing_pct, 2)},
            )
        )

    return findings


def _compare_duplicates(old_profile: DatasetProfile, new_profile: DatasetProfile) -> list[Finding]:
    """Compare dataset-level duplicate row counts and percentages."""
    old_count = old_profile.duplicate_row_count
    new_count = new_profile.duplicate_row_count
    old_pct = old_profile.duplicate_row_pct
    new_pct = new_profile.duplicate_row_pct

    delta_count = new_count - old_count
    delta_pct = new_pct - old_pct
    if delta_count == 0 and abs(delta_pct) < 0.01:
        return []

    severity = _duplicate_severity(delta_count, delta_pct)
    direction = "increased" if (delta_count > 0 or (delta_count == 0 and delta_pct > 0)) else "decreased"

    return [
        Finding(
            category="quality",
            severity=severity,
            column=None,
            title=f"Duplicate rows {direction}",
            detail=(
                f"Duplicate rows {direction} from {old_count} ({old_pct:.2f}%) "
                f"to {new_count} ({new_pct:.2f}%), a {delta_pct:+.2f} percentage-point change."
            ),
            old_value={"count": old_count, "pct": round(old_pct, 2)},
            new_value={"count": new_count, "pct": round(new_pct, 2)},
        )
    ]


def _compare_row_counts(old_profile: DatasetProfile, new_profile: DatasetProfile) -> list[Finding]:
    """Compare total row counts between dataset versions."""
    old_rows = old_profile.row_count
    new_rows = new_profile.row_count
    if old_rows == new_rows:
        return []

    severity = _row_count_severity(old_rows, new_rows)
    direction = "increased" if new_rows > old_rows else "decreased"

    if old_rows == 0:
        detail = f"Row count increased from 0 to {new_rows} rows."
    else:
        pct_change = ((new_rows - old_rows) / old_rows) * 100.0
        detail = (
            f"Row count {direction} from {old_rows} to {new_rows} rows "
            f"({pct_change:+.2f}%)."
        )

    return [
        Finding(
            category="quality",
            severity=severity,
            column=None,
            title=f"Row count {direction}",
            detail=detail,
            old_value=old_rows,
            new_value=new_rows,
        )
    ]


def compare_quality(old: pd.DataFrame, new: pd.DataFrame) -> list[Finding]:
    """Compare data quality metrics across two DataFrames using DatasetProfile.

    Detects:
    - Per-column missing-value count and percentage changes
    - Duplicate row count and percentage changes
    - Dataset row-count increases and decreases
    """
    if not isinstance(old, pd.DataFrame) or not isinstance(new, pd.DataFrame):
        raise TypeError("compare_quality expects two pandas DataFrames.")

    old_profile = profile_dataframe(old)
    new_profile = profile_dataframe(new)

    findings: list[Finding] = []
    findings.extend(_compare_missing_values(old_profile, new_profile))
    findings.extend(_compare_duplicates(old_profile, new_profile))
    findings.extend(_compare_row_counts(old_profile, new_profile))
    return findings
