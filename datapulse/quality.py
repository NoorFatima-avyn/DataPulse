"""Data-quality metrics compared across versions."""
import pandas as pd

from .models import Finding


def compare_quality(old: pd.DataFrame, new: pd.DataFrame) -> list[Finding]:
    """Return findings for:
    - per-column missing-rate increase (thresholds in docs/ARCHITECTURE.md)
    - duplicate-row count change
    - row-count change
    TODO: implement."""
    raise NotImplementedError
