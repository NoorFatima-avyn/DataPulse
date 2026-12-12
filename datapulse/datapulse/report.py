"""Report export."""
from .models import Finding


def to_markdown(findings: list[Finding], score: int) -> str:
    """Readable report: score, counts by severity, then findings grouped by severity
    with code references. TODO: implement."""
    raise NotImplementedError


def to_json(findings: list[Finding], score: int) -> str:
    """Machine-readable version of the same report. TODO: implement."""
    raise NotImplementedError
