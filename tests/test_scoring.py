"""Starter test showing the expected contract. Add tests alongside each analyzer."""
import pytest

from datapulse.models import Finding, Severity
from datapulse.scoring import health_score


@pytest.mark.skip(reason="enable when scoring is implemented")
def test_score_drops_with_severity():
    critical = Finding("schema", Severity.CRITICAL, "Column removed", "x", column="a")
    assert health_score([]) == 100
    assert health_score([critical]) == 85
