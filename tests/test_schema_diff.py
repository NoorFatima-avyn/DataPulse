"""Unit tests for datapulse.schema_diff."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from datapulse.loader import load_csv
from datapulse.models import Severity
from datapulse.schema_diff import compare_schema

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def test_unchanged_schema_returns_no_findings():
    df_old = pd.DataFrame({"id": [1, 2], "name": ["Alice", "Bob"]})
    df_new = pd.DataFrame({"id": [3, 4], "name": ["Cara", "Dan"]})

    assert compare_schema(df_old, df_new) == []


def test_added_and_removed_columns():
    df_old = pd.DataFrame({"id": [1, 2], "legacy_flag": [0, 1]})
    df_new = pd.DataFrame({"id": [1, 2], "signup_channel": ["web", "app"]})

    findings = compare_schema(df_old, df_new)
    by_col = {f.column: f for f in findings}

    assert len(findings) == 2
    assert by_col["legacy_flag"].category == "schema"
    assert by_col["legacy_flag"].severity == Severity.CRITICAL
    assert "removed" in by_col["legacy_flag"].title.lower()
    assert by_col["legacy_flag"].new_value is None

    assert by_col["signup_channel"].category == "schema"
    assert by_col["signup_channel"].severity == Severity.INFO
    assert "added" in by_col["signup_channel"].title.lower()
    assert by_col["signup_channel"].old_value is None


def test_data_type_changes():
    df_old = pd.DataFrame({"count": [1, 2], "status": [0, 1]})
    df_new = pd.DataFrame({"count": [1.0, 2.5], "status": ["no", "yes"]})

    findings = compare_schema(df_old, df_new)
    by_col = {f.column: f for f in findings}

    assert by_col["count"].severity == Severity.WARNING
    assert by_col["count"].old_value == "int64"
    assert by_col["count"].new_value == "float64"

    assert by_col["status"].severity == Severity.CRITICAL
    assert by_col["status"].old_value == "int64"
    assert by_col["status"].new_value == "str"


def test_renamed_columns_detected_without_duplicate_remove_add():
    df_old = pd.DataFrame(
        {
            "cust_id": [101, 102, 103, 104],
            "monthly_income": [50000.0, 62000.0, 75000.0, 81000.0],
        }
    )
    df_new = pd.DataFrame(
        {
            "customer_id": [101, 102, 103, 104],
            "income_monthly": [67500.0, 83700.0, 101250.0, 109350.0],
        }
    )

    findings = compare_schema(df_old, df_new)
    assert len(findings) == 2

    renames = {(f.old_value, f.new_value): f for f in findings}
    assert ("cust_id", "customer_id") in renames
    assert ("monthly_income", "income_monthly") in renames
    assert all(f.severity == Severity.CRITICAL for f in findings)


@pytest.mark.parametrize(
    ("old_df", "new_df", "old_col", "new_col"),
    [
        (
            pd.DataFrame({"first_name": ["Alice", "Bob", "Cara"]}),
            pd.DataFrame({"last_name": ["Smith", "Jones", "Khan"]}),
            "first_name",
            "last_name",
        ),
        (
            pd.DataFrame({"user_id": ["u1", "u2", "u3"]}),
            pd.DataFrame({"order_id": ["o1", "o2", "o3"]}),
            "user_id",
            "order_id",
        ),
        (
            pd.DataFrame({"age": [21, 35, 44]}),
            pd.DataFrame({"age_group": ["18-25", "26-40", "41+"]}),
            "age",
            "age_group",
        ),
        (
            pd.DataFrame({"score_a": [1, 2, 3]}),
            pd.DataFrame({"score_b": [1000, 2000, 3000]}),
            "score_a",
            "score_b",
        ),
        (
            pd.DataFrame({"is_active": [True, False, True]}),
            pd.DataFrame({"has_discount": [True, False, True]}),
            "is_active",
            "has_discount",
        ),
    ],
)
def test_similar_unrelated_columns_are_not_classified_as_renames(
    old_df: pd.DataFrame,
    new_df: pd.DataFrame,
    old_col: str,
    new_col: str,
):
    findings = compare_schema(old_df, new_df)
    titles = [f.title.lower() for f in findings]

    assert not any("rename" in t for t in titles)
    assert len(findings) == 2
    by_col = {f.column: f for f in findings}
    assert by_col[old_col].severity == Severity.CRITICAL
    assert by_col[new_col].severity == Severity.INFO


def test_sample_datasets_schema_comparison():
    df_v1 = load_csv(SAMPLE_DIR / "customers_v1.csv")
    df_v2 = load_csv(SAMPLE_DIR / "customers_v2.csv")

    findings = compare_schema(df_v1, df_v2)

    rename_findings = [f for f in findings if "rename" in f.title.lower()]
    assert len(rename_findings) == 1
    assert rename_findings[0].column == "monthly_income"
    assert rename_findings[0].old_value == "monthly_income"
    assert rename_findings[0].new_value == "income_monthly"
    assert rename_findings[0].severity == Severity.CRITICAL

    assert not any("removed" in f.title.lower() for f in findings)

    added = [f for f in findings if "added" in f.title.lower()]
    assert len(added) == 1
    assert added[0].column == "referral_code"
    assert added[0].severity == Severity.INFO

    dtype_changes = {f.column: f for f in findings if "type" in f.title.lower()}
    assert set(dtype_changes.keys()) == {"age", "churned"}
    assert dtype_changes["age"].severity == Severity.WARNING
    assert dtype_changes["churned"].severity == Severity.CRITICAL


def test_empty_and_invalid_inputs():
    empty_a = pd.DataFrame()
    empty_b = pd.DataFrame()
    assert compare_schema(empty_a, empty_b) == []

    with pytest.raises(TypeError):
        compare_schema({}, empty_b)  # type: ignore[arg-type]
