"""Unit tests for datapulse.drift."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from datapulse.drift import detect_drift, psi
from datapulse.loader import load_csv
from datapulse.models import Severity

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def test_psi_identical_and_zero_frequency_edge_cases():
    rng = np.random.default_rng(7)
    base = rng.normal(50, 10, size=200)
    assert psi(base, base) == pytest.approx(0.0, abs=1e-12)

    # Disjoint numeric arrays exercise zero-frequency quantile bins via epsilon smoothing.
    shifted = rng.normal(200, 10, size=200)
    val = psi(base, shifted)
    assert math.isfinite(val)
    assert val > 0.25

    # Categorical zero-frequency categories (unseen in expected or actual).
    cat_expected = ["A"] * 50 + ["B"] * 50
    cat_actual = ["A"] * 40 + ["C"] * 60
    cat_psi = psi(cat_expected, cat_actual)
    assert math.isfinite(cat_psi)
    assert cat_psi > 0.25

    # Empty / all-NaN inputs return 0.0 cleanly.
    assert psi([], []) == 0.0
    assert psi([np.nan, np.nan], [1.0, 2.0]) == 0.0

    with pytest.raises(ValueError):
        psi([1, 2, 3], [1, 2, 3], bins=1)


def test_identical_numerical_distributions_produce_no_findings():
    rng = np.random.default_rng(1)
    vals = rng.normal(100, 15, size=200)
    df_old = pd.DataFrame({"x": vals})
    df_new = pd.DataFrame({"x": vals.copy()})

    assert detect_drift(df_old, df_new) == []


def test_significant_numerical_shift_detected():
    rng = np.random.default_rng(42)
    df_old = pd.DataFrame({"income": rng.normal(50000, 5000, size=300)})
    df_new = pd.DataFrame({"income": rng.normal(68000, 5000, size=300)})

    findings = detect_drift(df_old, df_new)
    assert len(findings) == 1
    f = findings[0]
    assert f.category == "drift"
    assert f.severity == Severity.CRITICAL
    assert f.column == "income"
    assert f.new_value["psi"] > 0.25
    assert f.new_value["ks_p"] < 0.05


def test_small_practically_trivial_numerical_change_not_flagged():
    # Large sample where a tiny shift can have small KS p-value, yet PSI and Cohen's d are negligible.
    rng = np.random.default_rng(99)
    df_old = pd.DataFrame({"metric": rng.normal(100.0, 10.0, size=5000)})
    df_new = pd.DataFrame({"metric": rng.normal(100.3, 10.0, size=5000)})

    assert detect_drift(df_old, df_new) == []


def test_constant_numerical_columns():
    df_const_a = pd.DataFrame({"flag": [5.0] * 100})
    df_const_b = pd.DataFrame({"flag": [5.0] * 100})
    df_const_c = pd.DataFrame({"flag": [9.0] * 100})

    assert detect_drift(df_const_a, df_const_b) == []

    findings = detect_drift(df_const_a, df_const_c)
    assert len(findings) == 1
    assert findings[0].severity == Severity.CRITICAL


def test_empty_and_missing_value_heavy_columns():
    df_old = pd.DataFrame(
        {
            "all_nan": [np.nan] * 100,
            "mostly_nan": [1.0] * 10 + [np.nan] * 90,
        }
    )
    df_new = pd.DataFrame(
        {
            "all_nan": [np.nan] * 100,
            "mostly_nan": [50.0] * 10 + [np.nan] * 90,
        }
    )

    findings = detect_drift(df_old, df_new)
    # Neither should be reported as confirmed WARNING/CRITICAL drift (only 10 non-null < 30).
    assert not any(f.column == "all_nan" for f in findings)
    assert not any(f.severity in (Severity.WARNING, Severity.CRITICAL) for f in findings)
    assert detect_drift(pd.DataFrame(), pd.DataFrame()) == []


def test_identical_categorical_distributions_produce_no_findings():
    cats = ["Islamabad"] * 40 + ["Lahore"] * 35 + ["Karachi"] * 25
    df_old = pd.DataFrame({"city": cats})
    df_new = pd.DataFrame({"city": cats.copy()})

    assert detect_drift(df_old, df_new) == []


def test_new_and_disappearing_categories():
    df_old = pd.DataFrame({"tier": ["gold"] * 40 + ["silver"] * 40 + ["bronze"] * 20})
    df_new = pd.DataFrame({"tier": ["gold"] * 40 + ["silver"] * 35 + ["platinum"] * 25})

    findings = detect_drift(df_old, df_new)
    assert len(findings) == 1
    f = findings[0]
    assert f.severity == Severity.CRITICAL
    assert "platinum" in f.detail
    assert "bronze" in f.detail


def test_significant_categorical_proportion_shift():
    df_old = pd.DataFrame({"plan": ["free"] * 140 + ["pro"] * 40 + ["enterprise"] * 20})
    df_new = pd.DataFrame({"plan": ["free"] * 40 + ["pro"] * 80 + ["enterprise"] * 80})

    findings = detect_drift(df_old, df_new)
    assert len(findings) == 1
    f = findings[0]
    assert f.severity == Severity.CRITICAL
    assert f.new_value["psi"] > 0.25
    assert f.new_value["chi2_p"] is not None
    assert f.new_value["chi2_p"] < 0.05


@pytest.mark.parametrize(
    "column",
    ["id", "customer_id", "user_id", "record_id", "transaction_id"],
)
def test_named_high_cardinality_identifiers_are_excluded_from_categorical_drift(column: str):
    old_values = [f"C{index:03}" for index in range(1, 31)]
    new_values = [f"C{index:03}" for index in range(1, 33)]

    findings = detect_drift(
        pd.DataFrame({column: old_values}),
        pd.DataFrame({column: new_values}),
    )

    assert findings == []


def test_region_distribution_shift_is_still_detected():
    df_old = pd.DataFrame({"region": ["north"] * 60 + ["south"] * 40})
    df_new = pd.DataFrame({"region": ["north"] * 20 + ["south"] * 80})

    findings = detect_drift(df_old, df_new)

    assert len(findings) == 1
    assert findings[0].column == "region"
    assert findings[0].severity == Severity.CRITICAL


def test_non_identifier_name_containing_id_is_not_excluded():
    old_values = [f"V{index:03}" for index in range(1, 31)]
    new_values = [f"V{index:03}" for index in range(1, 33)]

    findings = detect_drift(
        pd.DataFrame({"validity": old_values}),
        pd.DataFrame({"validity": new_values}),
    )

    assert len(findings) == 1
    assert findings[0].column == "validity"
    assert findings[0].severity == Severity.CRITICAL


def test_identifier_name_without_high_uniqueness_is_not_excluded():
    df_old = pd.DataFrame({"customer_id": ["C001"] * 90 + ["C002"] * 10})
    df_new = pd.DataFrame({"customer_id": ["C001"] * 50 + ["C002"] * 50})

    findings = detect_drift(df_old, df_new)

    assert len(findings) == 1
    assert findings[0].column == "customer_id"
    assert findings[0].severity == Severity.CRITICAL


def test_unnamed_high_cardinality_identifier_fallback_is_preserved():
    old_values = [f"K{index:03}" for index in range(1, 61)]
    new_values = [f"K{index:03}" for index in range(1, 63)]

    findings = detect_drift(
        pd.DataFrame({"opaque_key": old_values}),
        pd.DataFrame({"opaque_key": new_values}),
    )

    assert findings == []


def test_numeric_drift_is_still_detected_for_identifier_named_column():
    df_old = pd.DataFrame({"customer_id": list(range(100))})
    df_new = pd.DataFrame({"customer_id": list(range(100, 200))})

    findings = detect_drift(df_old, df_new)

    assert len(findings) == 1
    assert findings[0].column == "customer_id"
    assert findings[0].severity == Severity.CRITICAL


def test_small_sample_sizes_never_emit_confirmed_drift():
    df_old_small = pd.DataFrame(
        {
            "val": list(range(15)),
            "cat": ["A"] * 8 + ["B"] * 7,
        }
    )
    df_new_small = pd.DataFrame(
        {
            "val": list(range(100, 115)),
            "cat": ["A"] * 2 + ["C"] * 13,
        }
    )

    findings = detect_drift(df_old_small, df_new_small)
    assert all(f.severity == Severity.INFO for f in findings)
    assert all("small sample" in f.title.lower() for f in findings)


def test_sparse_categories_skip_chi_square_safely():
    # 35 observations with many unique rare categories whose expected counts fall below Cochran rules.
    old_cats = [f"cat_{i}" for i in range(18)] + ["common"] * 17
    new_cats = [f"new_cat_{i}" for i in range(18)] + ["common"] * 17
    df_old = pd.DataFrame({"sparse": old_cats})
    df_new = pd.DataFrame({"sparse": new_cats})

    findings = detect_drift(df_old, df_new)
    assert len(findings) == 1
    f = findings[0]
    assert f.new_value["chi2_p"] is None
    assert "chi-square skipped" in f.detail.lower()


def test_sample_datasets_drift_detection():
    df_v1 = load_csv(SAMPLE_DIR / "customers_v1.csv")
    df_v2 = load_csv(SAMPLE_DIR / "customers_v2.csv")

    findings = detect_drift(df_v1, df_v2)
    by_col = {f.column: f for f in findings}

    # Casing shift in city ('Karachi' -> 'karachi') and date format shift in signup_date are caught.
    assert "city" in by_col
    assert by_col["city"].severity == Severity.CRITICAL
    assert "karachi" in by_col["city"].detail

    assert "signup_date" in by_col
    assert by_col["signup_date"].severity == Severity.CRITICAL

    # age only changed missingness (not distribution); customer_id did not drift;
    # churned changed logical type (handled by schema_diff).
    assert "age" not in by_col
    assert "customer_id" not in by_col
    assert "churned" not in by_col


def test_invalid_inputs():
    df = pd.DataFrame({"a": [1, 2, 3]})
    with pytest.raises(TypeError):
        detect_drift(df, [1, 2, 3])  # type: ignore[arg-type]
