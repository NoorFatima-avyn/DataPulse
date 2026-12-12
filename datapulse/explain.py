"""Plain-language explanations.

Primary: Gemini via REST (needs GEMINI_API_KEY in .env). Fallback: template text built
from the finding itself, so the demo never depends on the network.
Never print or log the API key.
"""
from .models import Finding


def explain(findings: list[Finding]) -> list[Finding]:
    """Fill `finding.explanation` for each finding. Must not raise if the API is
    unavailable; fall back silently. TODO: implement."""
    raise NotImplementedError
