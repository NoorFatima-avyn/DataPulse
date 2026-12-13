"""Unit tests for datapulse.explain."""
from __future__ import annotations

import json

import pytest
import requests

from datapulse.explain import explain
from datapulse.models import CodeReference, Finding, Severity


class _MockResponse:
    def __init__(self, text: str):
        self._text = text

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, object]:
        return {
            "candidates": [
                {"content": {"parts": [{"text": self._text}]}}
            ]
        }


@pytest.fixture
def isolate_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("datapulse.explain.load_dotenv", lambda **_kwargs: False)


def _finding() -> Finding:
    return Finding(
        category="quality",
        severity=Severity.WARNING,
        title="Missing values increased for private_column",
        detail="Missing rate changed from 0% to 17%; sentinel-sensitive-value",
        column="private_column",
        old_value="old-sensitive-value",
        new_value="new-sensitive-value",
        code_refs=[CodeReference(line=8, snippet="private code snippet")],
    )


def _response_text(explanations: list[str]) -> str:
    return json.dumps(explanations)


def test_missing_api_key_uses_repeatable_deterministic_fallback(
    monkeypatch: pytest.MonkeyPatch,
    isolate_dotenv: None,
):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    calls = []
    monkeypatch.setattr("datapulse.explain.requests.post", lambda *args, **kwargs: calls.append(args))
    finding = _finding()

    result = explain([finding])
    first_explanation = finding.explanation
    explain([finding])

    assert result[0] is finding
    assert first_explanation == finding.explanation
    assert "More entries are blank" in first_explanation
    assert "17%" not in first_explanation
    assert "Check the source of the blank entries" in finding.recommended_action
    assert calls == []


@pytest.mark.parametrize(
    ("finding", "explanation_text", "action_text"),
    [
        (
            Finding(
                "schema",
                Severity.CRITICAL,
                "Possible column rename: 'old_name' -> 'new_name'",
                "Rename confidence 96%; dtype object.",
                column="old_name",
            ),
            "may have been renamed",
            "previous column name",
        ),
        (
            Finding(
                "quality",
                Severity.WARNING,
                "Missing values increased in 'age'",
                "Missing rate changed from 0% to 17%.",
                column="age",
            ),
            "More entries are blank",
            "Check the source",
        ),
        (
            Finding(
                "drift",
                Severity.INFO,
                "Minor categorical drift in 'region'",
                "PSI=0.12; maximum category share shift 8%.",
                column="region",
            ),
            "mix of category labels changed",
            "Review which category shares changed",
        ),
        (
            Finding(
                "drift",
                Severity.CRITICAL,
                "Major numeric drift in 'income'",
                "Mean changed; PSI=0.651; KS p=0.001.",
                column="income",
            ),
            "distribution of numeric values changed",
            "validate affected thresholds",
        ),
    ],
)
def test_deterministic_fallback_explains_supported_change_types(
    monkeypatch: pytest.MonkeyPatch,
    isolate_dotenv: None,
    finding: Finding,
    explanation_text: str,
    action_text: str,
):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    original_severity = finding.severity
    original_category = finding.category

    explain([finding])

    assert finding.explanation is not None
    assert explanation_text.lower() in finding.explanation.lower()
    assert finding.detail not in finding.explanation
    assert finding.recommended_action is not None
    assert action_text.lower() in finding.recommended_action.lower()
    assert finding.severity == original_severity
    assert finding.category == original_category


def test_deterministic_fallback_handles_missing_or_null_text(
    monkeypatch: pytest.MonkeyPatch,
    isolate_dotenv: None,
):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    finding = Finding("other", Severity.INFO, None, None)  # type: ignore[arg-type]

    explain([finding])

    assert finding.explanation
    assert finding.recommended_action


def test_empty_findings_returns_same_list_without_request(
    monkeypatch: pytest.MonkeyPatch,
    isolate_dotenv: None,
):
    monkeypatch.setenv("GEMINI_API_KEY", "configured-test-key")
    calls = []
    monkeypatch.setattr("datapulse.explain.requests.post", lambda *args, **kwargs: calls.append(args))
    findings: list[Finding] = []

    assert explain(findings) is findings
    assert calls == []


def test_gemini_success_uses_minimal_metadata_and_auth_header(
    monkeypatch: pytest.MonkeyPatch,
    isolate_dotenv: None,
):
    api_key = "private-api-key"
    monkeypatch.setenv("GEMINI_API_KEY", api_key)
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    requests_seen: list[dict[str, object]] = []
    expected = "A change in blank entries may affect calculations using this field."

    def fake_post(url: str, **kwargs: object) -> _MockResponse:
        requests_seen.append({"url": url, **kwargs})
        return _MockResponse(_response_text([expected]))

    monkeypatch.setattr("datapulse.explain.requests.post", fake_post)
    finding = _finding()
    result = explain([finding])

    assert result[0] is finding
    assert finding.explanation == expected
    assert finding.recommended_action is not None
    assert "Check the source of the blank entries" in finding.recommended_action
    assert len(requests_seen) == 1
    request = requests_seen[0]
    assert request["url"].endswith("/models/test-model:generateContent")
    assert request["headers"] == {"x-goog-api-key": api_key}
    request_body = json.dumps(request["json"])
    for private_text in (
        api_key,
        "private_column",
        "sentinel-sensitive-value",
        "old-sensitive-value",
        "new-sensitive-value",
        "private code snippet",
        finding.title,
        finding.detail,
    ):
        assert private_text not in request_body
    assert request["timeout"] == 10


def test_network_failure_uses_deterministic_fallback(
    monkeypatch: pytest.MonkeyPatch,
    isolate_dotenv: None,
):
    monkeypatch.setenv("GEMINI_API_KEY", "configured-test-key")

    def fail_request(*_args: object, **_kwargs: object) -> None:
        raise requests.Timeout("simulated network failure")

    monkeypatch.setattr("datapulse.explain.requests.post", fail_request)
    finding = _finding()

    explain([finding])

    assert finding.explanation is not None
    assert "More entries are blank" in finding.explanation
    assert finding.recommended_action is not None


@pytest.mark.parametrize(
    "response_text",
    [
        "not json",
        json.dumps({"explanation": "wrong response shape"}),
        json.dumps([""]),
        json.dumps(["x" * 501]),
        json.dumps(["first line\nsecond line"]),
        json.dumps(["```not plain text```"]),
    ],
)
def test_invalid_gemini_responses_use_deterministic_fallback(
    monkeypatch: pytest.MonkeyPatch,
    isolate_dotenv: None,
    response_text: str,
):
    monkeypatch.setenv("GEMINI_API_KEY", "configured-test-key")
    monkeypatch.setattr(
        "datapulse.explain.requests.post",
        lambda *_args, **_kwargs: _MockResponse(response_text),
    )
    finding = _finding()

    explain([finding])

    assert finding.explanation is not None
    assert "More entries are blank" in finding.explanation


def test_rejects_non_list_and_non_finding_inputs():
    with pytest.raises(TypeError, match="findings must be a list"):
        explain(None)  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="Expected Finding"):
        explain([object()])  # type: ignore[list-item]
