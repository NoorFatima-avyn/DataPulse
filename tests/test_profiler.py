"""Unit tests for datapulse.profiler."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from datapulse.loader import load_csv
from datapulse.profiler import profile_dataframe

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def test_profile_sample_datasets_missing_and_duplicates():
    df_v1 = load_csv(SAMPLE_DIR / "customers_v1.csv")
    df_v2 = load_csv(SAMPLE_DIR / "customers_v2.csv")

    p1 = profile_dataframe(df_v1)
    p2 = profile_dataframe(df_v2)

    assert p1.row_count == 1000
    assert p1.column_count == 6
    assert p1.duplicate_row_count == 0
    assert p1.total_missing_count == 0

    assert p2.row_count == 1030
    assert p2.column_count == 7
    assert p2.duplicate_row_count == 30
    assert p2.duplicate_row_pct == pytest.approx((30 / 1030) * 100, rel=1e-4)

    age_v2 = p2.get_column("age")
    assert age_v2 is not None
    expected_age_missing = int(df_v2["age"].isna().sum())
    assert age_v2.missing_count == expected_age_missing
    assert age_v2.missing_count >= 140
    assert age_v2.missing_pct == pytest.approx((expected_age_missing / 1030) * 100, rel=1e-4)
    assert p2.memory_bytes > 0


def test_profile_numeric_statistics():
    df = pd.DataFrame(
        {
            "score": [10.0, 20.0, 30.0, 40.0, np.nan],
            "single": [7.5, np.nan, np.nan, np.nan, np.nan],
            "all_nan": [np.nan, np.nan, np.nan, np.nan, np.nan],
        }
    )

    profile = profile_dataframe(df)

    score_col = profile.get_column("score")
    assert score_col is not None
    assert score_col.logical_type == "numeric"
    assert score_col.non_null_count == 4
    assert score_col.missing_count == 1
    assert score_col.missing_pct == 20.0
    assert score_col.numeric_stats is not None
    assert score_col.numeric_stats.count == 4
    assert score_col.numeric_stats.mean == pytest.approx(25.0)
    assert score_col.numeric_stats.median == pytest.approx(25.0)
    assert score_col.numeric_stats.std == pytest.approx(np.std([10.0, 20.0, 30.0, 40.0], ddof=1))
    assert score_col.numeric_stats.min == 10.0
    assert score_col.numeric_stats.q25 == pytest.approx(17.5)
    assert score_col.numeric_stats.q50 == pytest.approx(25.0)
    assert score_col.numeric_stats.q75 == pytest.approx(32.5)
    assert score_col.numeric_stats.max == 40.0

    single_col = profile.get_column("single")
    assert single_col is not None
    assert single_col.numeric_stats is not None
    assert single_col.numeric_stats.count == 1
    assert single_col.numeric_stats.std is None
    assert single_col.numeric_stats.mean == 7.5

    all_nan_col = profile.get_column("all_nan")
    assert all_nan_col is not None
    assert all_nan_col.numeric_stats is not None
    assert all_nan_col.numeric_stats.count == 0
    assert all_nan_col.numeric_stats.mean is None
    assert all_nan_col.numeric_stats.min is None


def test_profile_categorical_and_boolean_columns():
    df = pd.DataFrame(
        {
            "city": ["Lahore", "Karachi", "Lahore", "Islamabad", None],
            "active": [True, False, True, True, False],
            "empty_cat": pd.Series([None, None, None, None, None], dtype="object"),
        }
    )

    profile = profile_dataframe(df, top_n=2)

    city_col = profile.get_column("city")
    assert city_col is not None
    assert city_col.logical_type == "categorical"
    assert city_col.unique_count == 3
    assert city_col.missing_count == 1
    assert city_col.categorical_stats is not None
    assert city_col.categorical_stats.most_frequent == "Lahore"
    assert city_col.categorical_stats.most_frequent_count == 2
    assert len(city_col.categorical_stats.top_values) == 2

    active_col = profile.get_column("active")
    assert active_col is not None
    assert active_col.logical_type == "boolean"
    assert active_col.categorical_stats is not None
    assert active_col.categorical_stats.most_frequent == "True"
    assert active_col.categorical_stats.most_frequent_count == 3

    empty_cat = profile.get_column("empty_cat")
    assert empty_cat is not None
    assert empty_cat.categorical_stats is not None
    assert empty_cat.categorical_stats.count == 0
    assert empty_cat.categorical_stats.most_frequent is None
    assert empty_cat.categorical_stats.top_values == []


def test_profile_duplicate_rows_and_duplicate_column_names():
    df = pd.DataFrame([[1, 10], [1, 10], [2, 20]], columns=["id", "id"])
    profile = profile_dataframe(df)

    assert profile.row_count == 3
    assert profile.column_count == 2
    assert profile.duplicate_row_count == 1
    assert profile.columns[0].numeric_stats is not None
    assert profile.columns[1].numeric_stats is not None
    assert profile.columns[0].numeric_stats.max == 2.0
    assert profile.columns[1].numeric_stats.max == 20.0


def test_profile_empty_dataframes():
    empty_df = pd.DataFrame()
    p_empty = profile_dataframe(empty_df)

    assert p_empty.row_count == 0
    assert p_empty.column_count == 0
    assert p_empty.duplicate_row_count == 0
    assert p_empty.duplicate_row_pct == 0.0
    assert p_empty.total_missing_count == 0
    assert p_empty.total_missing_pct == 0.0
    assert p_empty.columns == []

    schema_only_df = pd.DataFrame({"num": pd.Series(dtype="float64"), "cat": pd.Series(dtype="str")})
    p_schema = profile_dataframe(schema_only_df)

    assert p_schema.row_count == 0
    assert p_schema.column_count == 2
    assert p_schema.get_column("num").numeric_stats.count == 0
    assert p_schema.get_column("cat").categorical_stats.count == 0


def test_profile_to_dict_and_validation():
    df = pd.DataFrame({"x": [1, 2, 3]})
    profile = profile_dataframe(df)
    serialized = profile.to_dict()

    assert serialized["row_count"] == 3
    assert serialized["column_count"] == 1
    assert serialized["columns"][0]["name"] == "x"

    with pytest.raises(TypeError):
        profile_dataframe([1, 2, 3])  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        profile_dataframe(df, top_n=0)
