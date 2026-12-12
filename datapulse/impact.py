"""Change-impact tracing: our differentiator.

Parse the user's Python code with `ast` and find where changed columns are used,
e.g. df["age"], df[["age", "city"]], df.age, df.loc[:, "age"].
"""
from .models import Finding


def find_column_usages(code: str) -> dict[str, list[tuple[int, str]]]:
    """Map column name -> [(line number, source line)].
    TODO: walk the AST (ast.Subscript with string / list-of-string slices, ast.Attribute)."""
    raise NotImplementedError


def trace_impact(code: str, findings: list[Finding]) -> list[Finding]:
    """Attach CodeReference objects to findings whose column the code uses, and
    escalate WARNING -> CRITICAL for those. Return the updated findings. TODO: implement."""
    raise NotImplementedError
