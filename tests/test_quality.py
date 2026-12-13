"""Unit tests for datapulse.quality."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from datapulse.loader import load_csv
from datapulse.models import Severity
from datapulse.quality import compare_quality

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def test_unchanged_datasets_return_no_findings():
    df_old = pd.DataFrame({"id": [1, 2, 3], "val": [10.0, np.nan, 30.0]})
    df_new = pd.DataFrame({"id": [1, 2, 3], "val": [10.0, np.nan, 30.0]})

    assert compare_quality(df_old, df_new) == []


def test_missing_value_increases_and_decreases():
    n = 100
    df_old = pd.DataFrame(
        {
            "minor_up": [1.0] * n,
            "warn_up": [1.0] * n,
            "crit_up": [1.0] * n,
            "improved": [np.nan] * 20 + [1.0] * 80,
        }
    )
    df_new = pd.DataFrame(
        {
            "minor_up": [np.nan] * 1 + [1.0] * 99,   # +1% -> INFO
            "warn_up": [np.nan] * 5 + [1.0] * 95,    # +5% -> WARNING
            "crit_up": [np.nan] * 15 + [1.0] * 85,   # +15% -> CRITICAL
            "improved": [np.nan] * 5 + [1.0] * 95,   # -15% -> INFO
        }
    )

    findings = compare_quality(df_old, df_new)
    by_col = {f.column: f for f in findings}

    assert by_col["minor_up"].severity == Severity.INFO
    assert by_col["minor_up"].old_value == {"count": 0, "pct": 0.0}
    assert by_col["minor_up"].new_value == {"count": 1, "pct": 1.0}

    assert by_col["warn_up"].severity == Severity.WARNING
    assert by_col["crit_up"].severity == Severity.CRITICAL

    assert by_col["improved"].severity == Severity.INFO
    assert "decreased" in by_col["improved"].title.lower()
    assert by_col["improved"].old_value == {"count": 20, "pct": 20.0}
    assert by_col["improved"].new_value == {"count": 5, "pct": 5.0}


def test_duplicate_row_increases_and_decreases():
    df_clean = pd.DataFrame({"id": list(range(100))})
    df_warn_dups = pd.DataFrame({"id": list(range(95)) + [0] * 5})   # 5 duplicates (5%) -> WARNING
    df_crit_dups = pd.DataFrame({"id": list(range(80)) + [0] * 20})  # 20 duplicates (20%) -> CRITICAL

    warn_findings = compare_quality(df_clean, df_warn_dups)
    assert len(warn_findings) == 1
    assert warn_findings[0].severity == Severity.WARNING
    assert warn_findings[0].column is None
    assert warn_findings[0].old_value == {"count": 0, "pct": 0.0}
    assert warn_findings[0].new_value == {"count": 5, "pct": 5.0}

    crit_findings = compare_quality(df_clean, df_crit_dups)
    assert len(crit_findings) == 1
    assert crit_findings[0].severity == Severity.CRITICAL

    reduced_findings = compare_quality(df_crit_dups, df_clean)
    assert len(reduced_findings) == 1
    assert reduced_findings[0].severity == Severity.INFO
    assert "decreased" in reduced_findings[0].title.lower()


def test_row_count_changes():
    df_100 = pd.DataFrame({"id": list(range(100))})
    df_110 = pd.DataFrame({"id": list(range(110))})   # +10% -> INFO
    df_70 = pd.DataFrame({"id": list(range(70))})     # -30% -> WARNING
    df_40 = pd.DataFrame({"id": list(range(40))})     # -60% -> CRITICAL

    f_info = compare_quality(df_100, df_110)
    assert len(f_info) == 1
    assert f_info[0].severity == Severity.INFO
    assert f_info[0].old_value == 100
    assert f_info[0].new_value == 110

    f_warn = compare_quality(df_100, df_70)
    assert len(f_warn) == 1
    assert f_warn[0].severity == Severity.WARNING
    assert "decreased" in f_warn[0].title.lower()

    f_crit = compare_quality(df_100, df_40)
    assert len(f_crit) == 1
    assert f_crit[0].severity == Severity.CRITICAL


def test_empty_datasets_and_edge_cases():
    empty = pd.DataFrame({"a": pd.Series(dtype="float64")})
    populated = pd.DataFrame({"a": [1.0, 2.0, 3.0]})

    assert compare_quality(empty, empty) == []

    from_empty = compare_quality(empty, populated)
    assert len(from_empty) == 1
    assert from_empty[0].severity == Severity.INFO
    assert from_empty[0].old_value == 0
    assert from_empty[0].new_value == 3

    to_empty = compare_quality(populated, empty)
    assert len(to_empty) == 1
    assert to_empty[0].severity == Severity.CRITICAL
    assert to_empty[0].old_value == 3
    assert to_empty[0].new_value == 0

    with pytest.raises(TypeError):
        compare_quality(empty, [1, 2])  # type: ignore[arg-type]


def test_sample_datasets_quality_comparison():
    df_v1 = load_csv(SAMPLE_DIR / "customers_v1.csv")
    df_v2 = load_csv(SAMPLE_DIR / "customers_v2.csv")

    findings = compare_quality(df_v1, df_v2)

    age_missing = [f for f in findings if f.column == "age"]
    assert len(age_missing) == 1
    assert age_missing[0].severity == Severity.CRITICAL
    assert age_missing[0].old_value["count"] == 0
    assert age_missing[0].new_value["count"] >= 140

    dup_findings = [f for f in findings if "duplicate" in f.title.lower()]
    assert len(dup_findings) == 1
    assert dup_findings[0].severity == Severity.WARNING
    assert dup_findings[0].old_value == {"count": 0, "pct": 0.0}
    assert dup_findings[0].new_value["count"] == 30

    row_findings = [f for f in findings if "row count" in f.title.lower()]
    assert len(row_findings) == 1
    assert row_findings[0].severity == Severity.INFO
    assert row_findings[0].old_value == 1000
    assert row_findings[0].new_value == 1030
