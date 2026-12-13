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
    assert "Warning quality finding for column 'private_column'" in first_explanation
    assert "Missing rate changed from 0% to 17%" in first_explanation
    assert "Investigate the upstream data process" in first_explanation
    assert calls == []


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
    expected = "This quality change may affect downstream analysis; check the input process."

    def fake_post(url: str, **kwargs: object) -> _MockResponse:
        requests_seen.append({"url": url, **kwargs})
        return _MockResponse(_response_text([expected]))

    monkeypatch.setattr("datapulse.explain.requests.post", fake_post)
    finding = _finding()
    result = explain([finding])

    assert result[0] is finding
    assert finding.explanation == expected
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
    assert "Missing rate changed from 0% to 17%" in finding.explanation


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
    assert "Missing rate changed from 0% to 17%" in finding.explanation


def test_rejects_non_list_and_non_finding_inputs():
    with pytest.raises(TypeError, match="findings must be a list"):
        explain(None)  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="Expected Finding"):
        explain([object()])  # type: ignore[list-item]
