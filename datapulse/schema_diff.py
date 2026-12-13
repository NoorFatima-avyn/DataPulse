"""Structural comparison of two pandas DataFrames."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

import pandas as pd

from .models import Finding, Severity

_CAMEL_BOUNDARY_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_SAMPLE_SIZE = 500


def _get_series(df: pd.DataFrame, col_name: str) -> pd.Series:
    """Return a single Series for a column name even if df has duplicate headers."""
    selected = df[col_name]
    if isinstance(selected, pd.DataFrame):
        return selected.iloc[:, 0]
    return selected


def _logical_type(series: pd.Series) -> str:
    """Map pandas dtypes to broad compatible type families."""
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    return "categorical"


def _tokenize_name(name: str) -> list[str]:
    """Split snake_case, kebab-case, spaces, and camelCase column names into tokens."""
    expanded = _CAMEL_BOUNDARY_RE.sub(" ", str(name))
    tokens = [tok.lower() for tok in re.split(r"[_\-\s\.]+", expanded) if tok]
    return tokens or [str(name).lower()]


def _name_similarity(old_name: str, new_name: str) -> tuple[float, float]:
    """Return (overall_similarity, token_jaccard) in [0.0, 1.0]."""
    old_tokens = _tokenize_name(old_name)
    new_tokens = _tokenize_name(new_name)

    old_joined = " ".join(old_tokens)
    new_joined = " ".join(new_tokens)
    raw_seq = SequenceMatcher(None, old_joined, new_joined).ratio()

    old_sorted = " ".join(sorted(old_tokens))
    new_sorted = " ".join(sorted(new_tokens))
    sorted_seq = SequenceMatcher(None, old_sorted, new_sorted).ratio()

    old_set = set(old_tokens)
    new_set = set(new_tokens)
    union = old_set | new_set
    token_jaccard = len(old_set & new_set) / len(union) if union else 0.0

    overall = max(raw_seq, (sorted_seq + token_jaccard) / 2.0)
    return overall, token_jaccard


def _sampled_value_compatibility(
    old_series: pd.Series,
    new_series: pd.Series,
    logical_type: str,
) -> tuple[float | None, bool]:
    """Evaluate value overlap / numeric range compatibility on non-null samples.

    Returns (jaccard_overlap_or_None, range_compatible).
    """
    old_non_null = old_series.dropna()
    new_non_null = new_series.dropna()
    if old_non_null.empty or new_non_null.empty:
        return None, True

    old_sample = old_non_null.iloc[:_SAMPLE_SIZE]
    new_sample = new_non_null.iloc[:_SAMPLE_SIZE]

    if logical_type == "numeric":
        old_num = pd.to_numeric(old_sample, errors="coerce").dropna()
        new_num = pd.to_numeric(new_sample, errors="coerce").dropna()
        if old_num.empty or new_num.empty:
            return None, True

        old_vals = {round(float(v), 6) for v in old_num}
        new_vals = {round(float(v), 6) for v in new_num}
        union = old_vals | new_vals
        jaccard = len(old_vals & new_vals) / len(union) if union else 0.0

        old_min, old_max = float(old_num.min()), float(old_num.max())
        new_min, new_max = float(new_num.min()), float(new_num.max())
        ranges_overlap = max(old_min, new_min) <= min(old_max, new_max)
        return jaccard, ranges_overlap

    old_strs = {str(v) for v in old_sample}
    new_strs = {str(v) for v in new_sample}
    union = old_strs | new_strs
    jaccard = len(old_strs & new_strs) / len(union) if union else 0.0
    return jaccard, jaccard > 0.0


def _score_rename_candidate(
    old_name: str,
    new_name: str,
    old_series: pd.Series,
    new_series: pd.Series,
) -> float | None:
    """Return a confidence score in [0.0, 1.0] if pair looks like a rename, else None."""
    old_logical = _logical_type(old_series)
    new_logical = _logical_type(new_series)
    if old_logical != new_logical:
        return None

    name_sim, token_jaccard = _name_similarity(old_name, new_name)
    if name_sim < 0.60:
        return None

    value_overlap, domain_compatible = _sampled_value_compatibility(
        old_series, new_series, old_logical
    )

    # Strong token-equivalent renames (e.g., monthly_income -> income_monthly)
    # require compatible value domains when non-empty.
    if token_jaccard >= 0.90 or name_sim >= 0.92:
        if value_overlap is not None and not domain_compatible:
            return None
        overlap_bonus = 0.0 if value_overlap is None else 0.1 * value_overlap
        return min(1.0, 0.85 * name_sim + 0.15 + overlap_bonus)

    # Partial name similarity (e.g., cust_id -> customer_id) requires explicit value overlap
    # so distinct columns like first_name vs last_name or user_id vs order_id are not paired.
    if value_overlap is None or value_overlap < 0.50:
        return None

    return min(1.0, 0.60 * name_sim + 0.40 * value_overlap)


def _match_renames(
    old: pd.DataFrame,
    new: pd.DataFrame,
    removed: list[str],
    added: list[str],
) -> list[tuple[str, str, float]]:
    """Find cautious 1-to-1 rename pairs ordered by confidence."""
    candidates: list[tuple[float, str, str]] = []
    for old_col in removed:
        old_series = _get_series(old, old_col)
        for new_col in added:
            new_series = _get_series(new, new_col)
            score = _score_rename_candidate(old_col, new_col, old_series, new_series)
            if score is not None:
                candidates.append((score, old_col, new_col))

    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
    matched_old: set[str] = set()
    matched_new: set[str] = set()
    matches: list[tuple[str, str, float]] = []

    for score, old_col, new_col in candidates:
        if old_col in matched_old or new_col in matched_new:
            continue
        matched_old.add(old_col)
        matched_new.add(new_col)
        matches.append((old_col, new_col, score))

    return matches


def compare_schema(old: pd.DataFrame, new: pd.DataFrame) -> list[Finding]:
    """Compare schemas of two DataFrames and return structured schema Findings.

    Detects:
    - Cautiously matched column renames (CRITICAL)
    - Removed columns (CRITICAL)
    - Added columns (INFO)
    - Data type changes on shared columns (CRITICAL for cross-family changes,
      WARNING for within-family numeric/width changes such as int64 -> float64)
    """
    if not isinstance(old, pd.DataFrame) or not isinstance(new, pd.DataFrame):
        raise TypeError("compare_schema expects two pandas DataFrames.")

    old_cols = list(dict.fromkeys(str(c) for c in old.columns))
    new_cols = list(dict.fromkeys(str(c) for c in new.columns))
    old_set = set(old_cols)
    new_set = set(new_cols)

    removed = [c for c in old_cols if c not in new_set]
    added = [c for c in new_cols if c not in old_set]
    shared = [c for c in old_cols if c in new_set]

    findings: list[Finding] = []

    renames = _match_renames(old, new, removed, added)
    renamed_old = {old_col for old_col, _, _ in renames}
    renamed_new = {new_col for _, new_col, _ in renames}

    for old_col, new_col, confidence in renames:
        old_series = _get_series(old, old_col)
        new_series = _get_series(new, new_col)
        logical = _logical_type(old_series)
        findings.append(
            Finding(
                category="schema",
                severity=Severity.CRITICAL,
                column=old_col,
                title=f"Possible column rename: '{old_col}' -> '{new_col}'",
                detail=(
                    f"Column '{old_col}' ({old_series.dtype}) appears to have been renamed to "
                    f"'{new_col}' ({new_series.dtype}) with compatible {logical} data "
                    f"(confidence {confidence:.0%})."
                ),
                old_value=old_col,
                new_value=new_col,
            )
        )

    for col in removed:
        if col in renamed_old:
            continue
        dtype_str = str(_get_series(old, col).dtype)
        findings.append(
            Finding(
                category="schema",
                severity=Severity.CRITICAL,
                column=col,
                title=f"Column removed: '{col}'",
                detail=(
                    f"Column '{col}' (dtype {dtype_str}) is present in the old dataset "
                    "but missing in the new dataset."
                ),
                old_value=dtype_str,
                new_value=None,
            )
        )

    for col in added:
        if col in renamed_new:
            continue
        dtype_str = str(_get_series(new, col).dtype)
        findings.append(
            Finding(
                category="schema",
                severity=Severity.INFO,
                column=col,
                title=f"Column added: '{col}'",
                detail=f"New column '{col}' (dtype {dtype_str}) was added in the new dataset.",
                old_value=None,
                new_value=dtype_str,
            )
        )

    for col in shared:
        old_series = _get_series(old, col)
        new_series = _get_series(new, col)
        old_dtype = str(old_series.dtype)
        new_dtype = str(new_series.dtype)
        if old_dtype == new_dtype:
            continue

        old_logical = _logical_type(old_series)
        new_logical = _logical_type(new_series)
        is_cross_family = old_logical != new_logical
        severity = Severity.CRITICAL if is_cross_family else Severity.WARNING
        kind_label = "Incompatible data type change" if is_cross_family else "Data type widened or changed"

        findings.append(
            Finding(
                category="schema",
                severity=severity,
                column=col,
                title=f"{kind_label}: '{col}'",
                detail=(
                    f"Column '{col}' changed dtype from {old_dtype} ({old_logical}) "
                    f"to {new_dtype} ({new_logical})."
                ),
                old_value=old_dtype,
                new_value=new_dtype,
            )
        )

    return findings
