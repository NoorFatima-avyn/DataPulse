from datapulse.models import Finding, Severity


def test_finding_defaults():
    f = Finding("schema", Severity.INFO, "Column added", "referral_code added")
    assert f.code_refs == []
    assert f.column is None
    assert f.recommended_action is None
