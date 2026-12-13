"""Structural comparison of two dataframes."""
import pandas as pd

from .models import Finding


def compare_schema(old: pd.DataFrame, new: pd.DataFrame) -> list[Finding]:
    """Return findings for:
    - removed columns (CRITICAL), added columns (INFO)
    - dtype changes on shared columns (CRITICAL)
    - likely renames: a removed + an added column with similar name / same dtype /
      overlapping values -> one 'possible rename' finding instead of two (CRITICAL)
    TODO: implement."""
    raise NotImplementedError
