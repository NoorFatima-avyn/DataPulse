"""Distribution drift between versions."""
import pandas as pd

from .models import Finding


def psi(expected, actual, bins: int = 10) -> float:
    """Population Stability Index. Rule of thumb: <0.1 stable, 0.1-0.25 moderate, >0.25 major.
    TODO: implement for numeric (quantile bins from `expected`) and categorical (category shares)."""
    raise NotImplementedError


def detect_drift(old: pd.DataFrame, new: pd.DataFrame) -> list[Finding]:
    """Compare shared columns: numeric mean/std shift + PSI; categorical PSI,
    new categories, disappeared categories. TODO: implement."""
    raise NotImplementedError
