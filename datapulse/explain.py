"""Plain-language explanations with an optional Gemini REST enhancement."""
from __future__ import annotations

import json
import os
from urllib.parse import quote

import requests
from dotenv import load_dotenv

from .models import Finding, Severity

_DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"
_REQUEST_TIMEOUT_SECONDS = 10
_MAX_EXPLANATION_LENGTH = 500
_ALLOWED_CATEGORIES = {"schema", "quality", "drift"}
_ALLOWED_SEVERITIES = {severity.value for severity in Severity}


def _category_action(category: str) -> str:
    if category == "schema":
        return "Review downstream assumptions and update affected schemas or transformations."
    if category == "quality":
        return "Investigate the upstream data process and confirm the appropriate handling."
    if category == "drift":
        return "Check for changes in the source population or process before relying on this data."
    return "Review the affected data and confirm whether follow-up is needed."


def _deterministic_explanation(finding: Finding) -> str:
    category = str(finding.category).strip().lower()
    severity = (
        finding.severity.value
        if isinstance(finding.severity, Severity)
        else str(finding.severity).strip().lower()
    )
    location = f" for column '{finding.column}'" if finding.column else ""
    context = finding.detail.strip() or finding.title.strip()
    summary = f"{severity.capitalize()} {category} finding{location}"
    if context:
        summary += f": {context}"
    action = _category_action(category)
    if context.endswith((".", "!", "?")):
        return f"{summary} {action}"
    return f"{summary}. {action}"


def _safe_issue_type(finding: Finding) -> str:
    """Map finding text to a fixed label without sending the text externally."""
    category = str(finding.category).strip().lower()
    text = f"{finding.title} {finding.detail}".lower()

    if category == "schema":
        if any(term in text for term in ("rename", "renamed", "removed", "missing column")):
            return "column removal or rename"
        if any(term in text for term in ("type", "dtype")):
            return "column type change"
        if "added" in text:
            return "column addition"
        return "other schema change"
    if category == "quality":
        if "missing" in text or "null" in text:
            return "missing-value change"
        if "duplicate" in text:
            return "duplicate-row change"
        if "row count" in text or "row-count" in text:
            return "row-count change"
        return "other data-quality change"
    if category == "drift":
        return "distribution change"
    return "other data change"


def _gemini_metadata(finding: Finding) -> dict[str, str]:
    category = str(finding.category).strip().lower()
    if category not in _ALLOWED_CATEGORIES:
        category = "other"

    severity = (
        finding.severity.value
        if isinstance(finding.severity, Severity)
        else str(finding.severity).strip().lower()
    )
    if severity not in _ALLOWED_SEVERITIES:
        severity = "unknown"

    return {
        "category": category,
        "severity": severity,
        "issue_type": _safe_issue_type(finding),
    }


def _extract_gemini_text(payload: object) -> str:
    if not isinstance(payload, dict):
        raise ValueError("Invalid Gemini response.")

    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("Gemini response has no candidates.")

    content = candidates[0].get("content") if isinstance(candidates[0], dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        raise ValueError("Gemini response has no content parts.")

    text_parts = [
        part["text"]
        for part in parts
        if isinstance(part, dict) and isinstance(part.get("text"), str)
    ]
    if not text_parts:
        raise ValueError("Gemini response contains no text.")
    return "".join(text_parts)


def _validate_explanations(raw_text: str, expected_count: int) -> list[str]:
    parsed = json.loads(raw_text)
    if not isinstance(parsed, list) or len(parsed) != expected_count:
        raise ValueError("Gemini returned an unexpected explanation list.")

    explanations: list[str] = []
    for text in parsed:
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text.strip()) > _MAX_EXPLANATION_LENGTH
            or "\n" in text
            or "\r" in text
            or "```" in text
            or any(ord(char) < 32 and char != "\t" for char in text)
        ):
            raise ValueError("Gemini returned an invalid explanation.")
        explanations.append(text.strip())
    return explanations


def _request_gemini_explanations(
    findings: list[Finding],
    api_key: str,
    model: str,
) -> list[str] | None:
    metadata = [_gemini_metadata(finding) for finding in findings]
    prompt = (
        "Write one concise, plain-language explanation for each item, in the same order. "
        "Describe the general implication and one useful check. Do not invent details or "
        "include values, column names, or code. Return only a JSON array of strings.\n"
        f"Items: {json.dumps(metadata, separators=(',', ':'))}"
    )
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{quote(model, safe='-._')}:generateContent"
    )

    try:
        response = requests.post(
            url,
            headers={"x-goog-api-key": api_key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            timeout=_REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        raw_text = _extract_gemini_text(response.json())
        return _validate_explanations(raw_text, len(findings))
    except (
        requests.RequestException,
        AttributeError,
        IndexError,
        KeyError,
        TypeError,
        ValueError,
    ):
        return None


def explain(findings: list[Finding]) -> list[Finding]:
    """Populate and return findings with plain-language explanations.

    Gemini is optional. Its request contains only coarse, allow-listed finding
    metadata; missing configuration or any request/response failure uses the
    deterministic local explanation instead.
    """
    if not isinstance(findings, list):
        raise TypeError("findings must be a list of Finding objects.")
    for finding in findings:
        if not isinstance(finding, Finding):
            raise TypeError(f"Expected Finding instances, got {type(finding).__name__}.")
    if not findings:
        return findings

    try:
        load_dotenv(override=False)
    except OSError:
        return _apply_fallbacks(findings)

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return _apply_fallbacks(findings)

    model = os.getenv("GEMINI_MODEL", _DEFAULT_GEMINI_MODEL).strip() or _DEFAULT_GEMINI_MODEL
    explanations = _request_gemini_explanations(findings, api_key, model)
    if explanations is None:
        return _apply_fallbacks(findings)

    for finding, explanation in zip(findings, explanations):
        finding.explanation = explanation
    return findings


def _apply_fallbacks(findings: list[Finding]) -> list[Finding]:
    for finding in findings:
        finding.explanation = _deterministic_explanation(finding)
    return findings
