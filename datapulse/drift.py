"""Statistical distribution drift detection between dataset versions."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from .models import Finding, Severity

EPSILON = 1e-6
MIN_SAMPLE_SIZE = 30
PSI_WARNING_THRESHOLD = 0.10
PSI_CRITICAL_THRESHOLD = 0.25
SIGNIFICANCE_ALPHA = 0.05
COHENS_D_SMALL = 0.20
COHENS_D_MEDIUM = 0.35
COHENS_D_LARGE = 0.80
STD_RATIO_WARNING = 1.50
NEW_CAT_SHARE_WARNING = 0.02
NEW_CAT_SHARE_CRITICAL = 0.10
MAX_PROP_DIFF_WARNING = 0.05
MAX_PROP_DIFF_MAJOR = 0.10
ID_CARDINALITY_RATIO = 0.90
ID_MIN_UNIQUE = 50


def _to_series(values: Any) -> pd.Series:
    """Coerce sequence or Series input into a pandas Series."""
    if isinstance(values, pd.Series):
        return values
    return pd.Series(values)


def _logical_type(series: pd.Series) -> str:
    """Classify Series into broad statistical type families."""
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    return "categorical"


def _get_series(df: pd.DataFrame, col_name: str) -> pd.Series:
    """Return a single Series for a column name even if df has duplicate headers."""
    selected = df[col_name]
    if isinstance(selected, pd.DataFrame):
        return selected.iloc[:, 0]
    return selected


def _psi_from_proportions(exp_counts: np.ndarray, act_counts: np.ndarray) -> float:
    """Compute epsilon-smoothed PSI from non-negative count arrays."""
    exp_total = float(exp_counts.sum())
    act_total = float(act_counts.sum())
    if exp_total <= 0 or act_total <= 0:
        return 0.0

    exp_p = np.clip(exp_counts / exp_total, EPSILON, None)
    act_p = np.clip(act_counts / act_total, EPSILON, None)
    exp_p = exp_p / exp_p.sum()
    act_p = act_p / act_p.sum()

    value = float(np.sum((act_p - exp_p) * np.log(act_p / exp_p)))
    if not math.isfinite(value):
        return 0.0
    return max(0.0, value)


def _categorical_psi(expected: pd.Series, actual: pd.Series) -> float:
    """Compute PSI across the union of stringified non-null categories."""
    exp_str = expected.dropna().astype(str)
    act_str = actual.dropna().astype(str)
    if exp_str.empty or act_str.empty:
        return 0.0

    exp_vc = exp_str.value_counts()
    act_vc = act_str.value_counts()
    categories = sorted(set(exp_vc.index) | set(act_vc.index))
    exp_counts = np.array([int(exp_vc.get(cat, 0)) for cat in categories], dtype=float)
    act_counts = np.array([int(act_vc.get(cat, 0)) for cat in categories], dtype=float)
    return _psi_from_proportions(exp_counts, act_counts)


def _finite_numeric_array(series: pd.Series) -> np.ndarray:
    """Extract finite float64 values from a numeric Series."""
    numeric = pd.to_numeric(series.dropna(), errors="coerce").dropna().to_numpy(dtype=float)
    if numeric.size == 0:
        return numeric
    return numeric[np.isfinite(numeric)]


def psi(expected: Any, actual: Any, bins: int = 10) -> float:
    """Calculate Population Stability Index (PSI) between expected and actual distributions.

    Uses quantile bins derived from `expected` for continuous numeric data, discrete value
    shares for constant/low-cardinality numeric data, and category shares for categorical
    or boolean data. Zero-frequency bins are handled with epsilon smoothing.
    """
    if bins < 2:
        raise ValueError("bins must be at least 2.")

    exp_series = _to_series(expected)
    act_series = _to_series(actual)

    exp_type = _logical_type(exp_series)
    act_type = _logical_type(act_series)

    if exp_type != "numeric" or act_type != "numeric":
        return _categorical_psi(exp_series, act_series)

    exp_vals = _finite_numeric_array(exp_series)
    act_vals = _finite_numeric_array(act_series)
    if exp_vals.size == 0 or act_vals.size == 0:
        return 0.0

    # Constant or very low-cardinality numeric columns cannot form multiple quantile bins.
    unique_exp = np.unique(exp_vals)
    if unique_exp.size <= 2:
        return _categorical_psi(pd.Series(exp_vals), pd.Series(act_vals))

    quantiles = np.linspace(0.0, 1.0, bins + 1)
    edges = np.unique(np.quantile(exp_vals, quantiles))
    if edges.size < 3:
        return _categorical_psi(pd.Series(exp_vals), pd.Series(act_vals))

    edges[0] = -np.inf
    edges[-1] = np.inf
    exp_counts, _ = np.histogram(exp_vals, bins=edges)
    act_counts, _ = np.histogram(act_vals, bins=edges)
    return _psi_from_proportions(exp_counts.astype(float), act_counts.astype(float))


def _pooled_std(old_vals: np.ndarray, new_vals: np.ndarray) -> float:
    """Compute pooled sample standard deviation for two arrays."""
    n1, n2 = old_vals.size, new_vals.size
    if n1 < 2 or n2 < 2:
        return 0.0
    s1 = float(np.std(old_vals, ddof=1))
    s2 = float(np.std(new_vals, ddof=1))
    denom = n1 + n2 - 2
    if denom <= 0:
        return 0.0
    return math.sqrt((((n1 - 1) * (s1**2)) + ((n2 - 1) * (s2**2))) / denom)


def _compare_numeric_drift(col: str, old_series: pd.Series, new_series: pd.Series) -> list[Finding]:
    """Run PSI, two-sample KS test, and effect-size checks on a numeric column."""
    old_vals = _finite_numeric_array(old_series)
    new_vals = _finite_numeric_array(new_series)
    n_old, n_new = int(old_vals.size), int(new_vals.size)
    if n_old == 0 or n_new == 0:
        return []

    # Identical sorted arrays have zero drift.
    if n_old == n_new and np.array_equal(np.sort(old_vals), np.sort(new_vals)):
        return []

    old_mean = float(np.mean(old_vals))
    new_mean = float(np.mean(new_vals))
    old_std = float(np.std(old_vals, ddof=1)) if n_old > 1 else 0.0
    new_std = float(np.std(new_vals, ddof=1)) if n_new > 1 else 0.0
    if old_std == 0.0 and new_std == 0.0 and old_mean == new_mean:
        return []

    psi_val = psi(old_vals, new_vals)

    if n_old < MIN_SAMPLE_SIZE or n_new < MIN_SAMPLE_SIZE:
        if psi_val < PSI_CRITICAL_THRESHOLD:
            return []
        return [
            Finding(
                category="drift",
                severity=Severity.INFO,
                column=col,
                title=f"Unconfirmed numeric shift in '{col}' (small sample)",
                detail=(
                    f"Column '{col}' shows PSI={psi_val:.3f} (mean {old_mean:.3g} -> {new_mean:.3g}), "
                    f"but sample size ({n_old} vs {n_new}) is below {MIN_SAMPLE_SIZE} "
                    "for reliable confirmation."
                ),
                old_value={"mean": round(old_mean, 4), "std": round(old_std, 4), "n": n_old},
                new_value={
                    "mean": round(new_mean, 4),
                    "std": round(new_std, 4),
                    "n": n_new,
                    "psi": round(psi_val, 4),
                },
            )
        ]

    ks_result = stats.ks_2samp(old_vals, new_vals)
    ks_stat = float(ks_result.statistic)
    ks_p = float(ks_result.pvalue)

    pooled = _pooled_std(old_vals, new_vals)
    if pooled > 0:
        cohens_d = abs(new_mean - old_mean) / pooled
    elif old_mean != new_mean:
        cohens_d = float("inf")
    else:
        cohens_d = 0.0

    if old_std > 0 and new_std > 0:
        std_ratio = max(old_std, new_std) / min(old_std, new_std)
    elif old_std == 0.0 and new_std == 0.0:
        std_ratio = 1.0
    else:
        std_ratio = float("inf")

    has_practical_shift = (
        psi_val >= PSI_WARNING_THRESHOLD
        or cohens_d >= COHENS_D_SMALL
        or std_ratio >= STD_RATIO_WARNING
    )
    if not has_practical_shift:
        return []

    if ks_p >= SIGNIFICANCE_ALPHA:
        if psi_val < PSI_CRITICAL_THRESHOLD:
            return []
        return [
            Finding(
                category="drift",
                severity=Severity.INFO,
                column=col,
                title=f"Unconfirmed numeric shift in '{col}'",
                detail=(
                    f"Column '{col}' has PSI={psi_val:.3f} (mean {old_mean:.3g} -> {new_mean:.3g}), "
                    f"but KS test is not statistically significant (p={ks_p:.3f})."
                ),
                old_value={"mean": round(old_mean, 4), "std": round(old_std, 4), "n": n_old},
                new_value={
                    "mean": round(new_mean, 4),
                    "std": round(new_std, 4),
                    "n": n_new,
                    "psi": round(psi_val, 4),
                    "ks_p": round(ks_p, 6),
                },
            )
        ]

    # Confirmed statistical AND practical shift.
    if psi_val > PSI_CRITICAL_THRESHOLD or (
        psi_val >= 0.15 and cohens_d >= COHENS_D_LARGE
    ):
        severity = Severity.CRITICAL
        level = "Major"
    elif psi_val >= PSI_WARNING_THRESHOLD or cohens_d >= COHENS_D_MEDIUM or std_ratio >= STD_RATIO_WARNING:
        severity = Severity.WARNING
        level = "Moderate"
    else:
        severity = Severity.INFO
        level = "Minor"

    d_text = "inf" if math.isinf(cohens_d) else f"{cohens_d:.2f}"
    return [
        Finding(
            category="drift",
            severity=severity,
            column=col,
            title=f"{level} numeric drift in '{col}'",
            detail=(
                f"Column '{col}' drifted: mean {old_mean:.3g} -> {new_mean:.3g}, "
                f"std {old_std:.3g} -> {new_std:.3g} (PSI={psi_val:.3f}, "
                f"KS={ks_stat:.3f}, p={ks_p:.4g}, d={d_text})."
            ),
            old_value={"mean": round(old_mean, 4), "std": round(old_std, 4), "n": n_old},
            new_value={
                "mean": round(new_mean, 4),
                "std": round(new_std, 4),
                "n": n_new,
                "psi": round(psi_val, 4),
                "ks_p": round(ks_p, 6),
            },
        )
    ]


def _run_chi_square_if_valid(
    exp_vc: pd.Series,
    act_vc: pd.Series,
    n_old: int,
    n_new: int,
) -> tuple[float | None, str | None]:
    """Run Pearson Chi-square homogeneity test only when Cochran assumptions hold.

    Checks directly against the 2 x K contingency table (requiring >=2 categories,
    no expected cell < 1, and >=80% of expected cells >= 5) so sparse categories
    or rare-category turnover are never masked or mis-tested.
    """
    if n_old == 0 or n_new == 0:
        return None, "empty inputs"

    all_cats = sorted(set(exp_vc.index) | set(act_vc.index))
    if len(all_cats) < 2:
        return None, "fewer than 2 categories"

    old_row = [int(exp_vc.get(cat, 0)) for cat in all_cats]
    new_row = [int(act_vc.get(cat, 0)) for cat in all_cats]
    table = np.array([old_row, new_row], dtype=float)
    row_sums = table.sum(axis=1, keepdims=True)
    col_sums = table.sum(axis=0, keepdims=True)
    expected = (row_sums @ col_sums) / float(table.sum())

    if expected.min() < 1.0 or float((expected >= 5.0).mean()) < 0.80:
        return None, "sparse expected frequencies violate Chi-square assumptions"

    _, p_value, _, _ = stats.chi2_contingency(table)
    return float(p_value), None


def _format_category_list(cats: list[str], limit: int = 3) -> str:
    """Format category names concisely for Finding details."""
    if len(cats) <= limit:
        return ", ".join(repr(c) for c in cats)
    shown = ", ".join(repr(c) for c in cats[:limit])
    return f"{shown}, and {len(cats) - limit} more"


def _is_identifier_like(col: str, exp_str: pd.Series, act_str: pd.Series) -> bool:
    """Detect high-cardinality identifier columns where category turnover is expected.

    The 90% uniqueness threshold is shared by named and unnamed identifiers. Named
    IDs can use it at any sample size; unnamed columns retain the 50-row safeguard.
    """
    n_old, n_new = len(exp_str), len(act_str)
    if n_old == 0 or n_new == 0:
        return False
    u_old = exp_str.nunique()
    u_new = act_str.nunique()
    if (u_old / n_old) < ID_CARDINALITY_RATIO or (u_new / n_new) < ID_CARDINALITY_RATIO:
        return False

    normalized_name = col.strip().lower()
    has_identifier_name = normalized_name == "id" or normalized_name.endswith("_id")
    if has_identifier_name:
        return True

    return n_old >= ID_MIN_UNIQUE and n_new >= ID_MIN_UNIQUE


def _compare_categorical_drift(col: str, old_series: pd.Series, new_series: pd.Series) -> list[Finding]:
    """Compare categorical proportions, new/disappeared categories, PSI, and Chi-square."""
    exp_str = old_series.dropna().astype(str)
    act_str = new_series.dropna().astype(str)
    n_old, n_new = int(len(exp_str)), int(len(act_str))
    if n_old == 0 or n_new == 0:
        return []

    if _is_identifier_like(col, exp_str, act_str):
        return []

    exp_vc = exp_str.value_counts()
    act_vc = act_str.value_counts()

    exp_set = set(exp_vc.index)
    act_set = set(act_vc.index)
    all_cats = sorted(exp_set | act_set)
    new_cats = sorted(act_set - exp_set)
    disappeared_cats = sorted(exp_set - act_set)

    exp_props = {cat: int(exp_vc.get(cat, 0)) / n_old for cat in all_cats}
    act_props = {cat: int(act_vc.get(cat, 0)) / n_new for cat in all_cats}
    max_prop_diff = max(abs(act_props[cat] - exp_props[cat]) for cat in all_cats)

    if max_prop_diff == 0.0 and not new_cats and not disappeared_cats:
        return []

    psi_val = _categorical_psi(exp_str, act_str)
    new_share = sum(act_props[cat] for cat in new_cats)
    disappeared_share = sum(exp_props[cat] for cat in disappeared_cats)

    top_old = str(exp_vc.index[0])
    top_new = str(act_vc.index[0])
    old_meta = {"unique": len(exp_vc), "top": top_old, "n": n_old}

    if n_old < MIN_SAMPLE_SIZE or n_new < MIN_SAMPLE_SIZE:
        if not new_cats and not disappeared_cats and psi_val < PSI_CRITICAL_THRESHOLD:
            return []
        notes: list[str] = []
        if new_cats:
            notes.append(f"new: {_format_category_list(new_cats)}")
        if disappeared_cats:
            notes.append(f"missing: {_format_category_list(disappeared_cats)}")
        extra = f" ({'; '.join(notes)})" if notes else ""
        return [
            Finding(
                category="drift",
                severity=Severity.INFO,
                column=col,
                title=f"Unconfirmed categorical shift in '{col}' (small sample)",
                detail=(
                    f"Column '{col}' shows PSI={psi_val:.3f}{extra}, but sample size "
                    f"({n_old} vs {n_new}) is below {MIN_SAMPLE_SIZE} for reliable confirmation."
                ),
                old_value=old_meta,
                new_value={"unique": len(act_vc), "top": top_new, "n": n_new, "psi": round(psi_val, 4)},
            )
        ]

    chi2_p, skip_reason = _run_chi_square_if_valid(exp_vc, act_vc, n_old, n_new)

    has_notable_turnover = (
        new_share >= NEW_CAT_SHARE_WARNING or disappeared_share >= NEW_CAT_SHARE_WARNING
    )
    has_practical_shift = (
        psi_val >= PSI_WARNING_THRESHOLD
        or max_prop_diff >= MAX_PROP_DIFF_WARNING
        or has_notable_turnover
    )

    if not has_practical_shift and not new_cats and not disappeared_cats:
        return []

    if not has_practical_shift and (new_cats or disappeared_cats):
        # Trace appearance/disappearance of rare categories (<2% share) as INFO.
        parts = []
        if new_cats:
            parts.append(f"new ({_format_category_list(new_cats)}, {new_share:.1%} share)")
        if disappeared_cats:
            cats_text = _format_category_list(disappeared_cats)
            parts.append(f"disappeared ({cats_text}, {disappeared_share:.1%} prior share)")
        return [
            Finding(
                category="drift",
                severity=Severity.INFO,
                column=col,
                title=f"Rare category change in '{col}'",
                detail=f"Column '{col}' has minor category changes: {'; '.join(parts)} (PSI={psi_val:.3f}).",
                old_value=old_meta,
                new_value={
                    "unique": len(act_vc),
                    "top": top_new,
                    "n": n_new,
                    "psi": round(psi_val, 4),
                    "chi2_p": round(chi2_p, 6) if chi2_p is not None else None,
                },
            )
        ]

    if chi2_p is not None and chi2_p >= SIGNIFICANCE_ALPHA and not has_notable_turnover:
        if psi_val < PSI_CRITICAL_THRESHOLD:
            return []
        return [
            Finding(
                category="drift",
                severity=Severity.INFO,
                column=col,
                title=f"Unconfirmed categorical shift in '{col}'",
                detail=(
                    f"Column '{col}' has PSI={psi_val:.3f}, but Chi-square test is not "
                    f"statistically significant (p={chi2_p:.3f})."
                ),
                old_value=old_meta,
                new_value={
                    "unique": len(act_vc),
                    "top": top_new,
                    "n": n_new,
                    "psi": round(psi_val, 4),
                    "chi2_p": round(chi2_p, 6),
                },
            )
        ]

    if (
        psi_val > PSI_CRITICAL_THRESHOLD
        or new_share >= NEW_CAT_SHARE_CRITICAL
        or disappeared_share >= NEW_CAT_SHARE_CRITICAL
    ):
        severity = Severity.CRITICAL
        level = "Major"
    elif (
        psi_val >= PSI_WARNING_THRESHOLD
        or max_prop_diff >= MAX_PROP_DIFF_MAJOR
        or has_notable_turnover
    ):
        severity = Severity.WARNING
        level = "Moderate"
    else:
        severity = Severity.INFO
        level = "Minor"

    reasons: list[str] = [f"PSI={psi_val:.3f}", f"max share shift {max_prop_diff:.1%}"]
    if new_cats:
        reasons.append(f"new categories: {_format_category_list(new_cats)} ({new_share:.1%})")
    if disappeared_cats:
        reasons.append(
            f"disappeared categories: {_format_category_list(disappeared_cats)} ({disappeared_share:.1%})"
        )
    if chi2_p is not None:
        reasons.append(f"Chi-square p={chi2_p:.4g}")
    elif skip_reason:
        reasons.append(f"Chi-square skipped ({skip_reason})")

    return [
        Finding(
            category="drift",
            severity=severity,
            column=col,
            title=f"{level} categorical drift in '{col}'",
            detail=f"Column '{col}' distribution changed: {'; '.join(reasons)}.",
            old_value=old_meta,
            new_value={
                "unique": len(act_vc),
                "top": top_new,
                "n": n_new,
                "psi": round(psi_val, 4),
                "chi2_p": round(chi2_p, 6) if chi2_p is not None else None,
            },
        )
    ]


def detect_drift(old: pd.DataFrame, new: pd.DataFrame) -> list[Finding]:
    """Detect statistically and practically significant distribution drift across shared columns.

    Applies PSI, SciPy Kolmogorov-Smirnov (numeric) and Chi-square (categorical, when
    assumptions hold), minimum sample-size guards, and effect-size filtering.
    """
    if not isinstance(old, pd.DataFrame) or not isinstance(new, pd.DataFrame):
        raise TypeError("detect_drift expects two pandas DataFrames.")

    old_cols = list(dict.fromkeys(str(c) for c in old.columns))
    new_set = set(str(c) for c in new.columns)
    shared = [c for c in old_cols if c in new_set]

    findings: list[Finding] = []
    for col in shared:
        old_series = _get_series(old, col)
        new_series = _get_series(new, col)
        old_type = _logical_type(old_series)
        new_type = _logical_type(new_series)

        # Incompatible type changes (e.g., int64 -> str) are reported by schema_diff.
        if old_type != new_type:
            continue

        if old_type == "numeric":
            findings.extend(_compare_numeric_drift(col, old_series, new_series))
        else:
            findings.extend(_compare_categorical_drift(col, old_series, new_series))

    return findings
