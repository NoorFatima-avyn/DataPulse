"""Health score."""
from .models import Finding


def health_score(findings: list[Finding]) -> int:
    """100 - (15*critical + 5*warning + 1*info), clamped to 0..100.
    TODO: implement; keep weights as named constants and document them in docs/ARCHITECTURE.md."""
    raise NotImplementedError
