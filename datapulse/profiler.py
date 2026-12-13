"""Dataset profiling for individual pandas DataFrames."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class NumericStats:
    """Descriptive statistics for a numeric column."""

    count: int
    mean: float | None = None
    median: float | None = None
    std: float | None = None
    min: float | None = None
    q25: float | None = None
    q50: float | None = None
    q75: float | None = None
    max: float | None = None


@dataclass(frozen=True)
class ValueCount:
    """Frequency entry for a categorical, boolean, or datetime value."""

    value: str
    count: int


@dataclass(frozen=True)
class CategoricalStats:
    """Frequency and cardinality summary for a non-numeric column."""

    count: int
    unique_count: int
    most_frequent: str | None = None
    most_frequent_count: int = 0
    top_values: list[ValueCount] = field(default_factory=list)


@dataclass(frozen=True)
class ColumnProfile:
    """Profile summary for a single DataFrame column."""

    name: str
    dtype: str
    logical_type: str  # "numeric" | "boolean" | "datetime" | "categorical"
    non_null_count: int
    missing_count: int
    missing_pct: float
    unique_count: int
    memory_bytes: int
    numeric_stats: NumericStats | None = None
    categorical_stats: CategoricalStats | None = None


@dataclass(frozen=True)
class DatasetProfile:
    """Complete structural and statistical profile for a single DataFrame."""

    row_count: int
    column_count: int
    duplicate_row_count: int
    duplicate_row_pct: float
    total_missing_count: int
    total_missing_pct: float
    memory_bytes: int
    columns: list[ColumnProfile] = field(default_factory=list)

    def get_column(self, name: str) -> ColumnProfile | None:
        """Return the first matching ColumnProfile by column name, if present."""
        for col in self.columns:
            if col.name == name:
                return col
        return None

    def to_dict(self) -> dict[str, Any]:
        """Serialize the dataset profile to plain JSON-compatible dictionaries."""
        return asdict(self)


def _safe_float(value: Any) -> float | None:
    """Convert scalar numeric output to finite Python float, or None if NaN/infinite."""
    if value is None or pd.isna(value):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    return numeric


def _classify_series(series: pd.Series) -> str:
    """Classify a Series into a logical profiler type."""
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    return "categorical"


def _compute_numeric_stats(series: pd.Series) -> NumericStats:
    """Compute descriptive statistics and quartiles for a numeric Series."""
    non_null = pd.to_numeric(series.dropna(), errors="coerce").dropna()
    count = int(len(non_null))
    if count == 0:
        return NumericStats(count=0)

    quantiles = non_null.quantile([0.25, 0.50, 0.75])
    return NumericStats(
        count=count,
        mean=_safe_float(non_null.mean()),
        median=_safe_float(non_null.median()),
        std=_safe_float(non_null.std()),
        min=_safe_float(non_null.min()),
        q25=_safe_float(quantiles.loc[0.25]),
        q50=_safe_float(quantiles.loc[0.50]),
        q75=_safe_float(quantiles.loc[0.75]),
        max=_safe_float(non_null.max()),
    )


def _safe_unique_count(series: pd.Series) -> int:
    """Count distinct non-null values, falling back to stringified values if unhashable."""
    non_null = series.dropna()
    if non_null.empty:
        return 0
    try:
        return int(non_null.nunique(dropna=True))
    except TypeError:
        return int(non_null.astype(str).nunique(dropna=True))


def _compute_categorical_stats(series: pd.Series, top_n: int) -> CategoricalStats:
    """Compute cardinality and top value counts for non-numeric Series."""
    non_null = series.dropna()
    count = int(len(non_null))
    if count == 0:
        return CategoricalStats(count=0, unique_count=0)

    as_text = non_null.astype(str)
    counts = as_text.value_counts()
    # Deterministic tie-breaking: descending count, then ascending string value.
    sorted_items = sorted(counts.items(), key=lambda item: (-int(item[1]), str(item[0])))
    limited = sorted_items[: max(0, top_n)]
    top_values = [ValueCount(value=str(val), count=int(freq)) for val, freq in limited]

    most_frequent = top_values[0].value if top_values else None
    most_frequent_count = top_values[0].count if top_values else 0

    return CategoricalStats(
        count=count,
        unique_count=_safe_unique_count(series),
        most_frequent=most_frequent,
        most_frequent_count=most_frequent_count,
        top_values=top_values,
    )


def _safe_duplicate_row_count(df: pd.DataFrame) -> int:
    """Count duplicate rows safely, including empty or unhashable-object DataFrames."""
    if df.empty:
        return 0
    try:
        return int(df.duplicated().sum())
    except TypeError:
        normalized = df.astype(str)
        return int(normalized.duplicated().sum())


def _profile_column(name: str, series: pd.Series, row_count: int, top_n: int) -> ColumnProfile:
    """Build a ColumnProfile for a single positional Series."""
    missing_count = int(series.isna().sum())
    non_null_count = row_count - missing_count
    missing_pct = round((missing_count / row_count) * 100.0, 4) if row_count > 0 else 0.0
    logical_type = _classify_series(series)
    unique_count = _safe_unique_count(series)
    memory_bytes = int(series.memory_usage(deep=True, index=False))

    numeric_stats = _compute_numeric_stats(series) if logical_type == "numeric" else None
    categorical_stats = (
        _compute_categorical_stats(series, top_n=top_n) if logical_type != "numeric" else None
    )

    return ColumnProfile(
        name=name,
        dtype=str(series.dtype),
        logical_type=logical_type,
        non_null_count=non_null_count,
        missing_count=missing_count,
        missing_pct=missing_pct,
        unique_count=unique_count,
        memory_bytes=memory_bytes,
        numeric_stats=numeric_stats,
        categorical_stats=categorical_stats,
    )


def profile_dataframe(df: pd.DataFrame, *, top_n: int = 5) -> DatasetProfile:
    """Profile a single pandas DataFrame with structural, quality, and summary metrics."""
    if not isinstance(df, pd.DataFrame):
        raise TypeError(f"Expected a pandas DataFrame, got {type(df).__name__}.")
    if top_n < 1:
        raise ValueError("top_n must be at least 1.")

    row_count = int(len(df))
    column_count = int(len(df.columns))
    duplicate_row_count = _safe_duplicate_row_count(df)
    duplicate_row_pct = (
        round((duplicate_row_count / row_count) * 100.0, 4) if row_count > 0 else 0.0
    )

    # Index by position so manually constructed DataFrames with duplicate column names never fail.
    columns = [
        _profile_column(
            name=str(col_name),
            series=df.iloc[:, idx],
            row_count=row_count,
            top_n=top_n,
        )
        for idx, col_name in enumerate(df.columns)
    ]

    total_cells = row_count * column_count
    total_missing_count = sum(col.missing_count for col in columns)
    total_missing_pct = (
        round((total_missing_count / total_cells) * 100.0, 4) if total_cells > 0 else 0.0
    )
    memory_bytes = int(df.memory_usage(deep=True).sum())

    return DatasetProfile(
        row_count=row_count,
        column_count=column_count,
        duplicate_row_count=duplicate_row_count,
        duplicate_row_pct=duplicate_row_pct,
        total_missing_count=total_missing_count,
        total_missing_pct=total_missing_pct,
        memory_bytes=memory_bytes,
        columns=columns,
    )
