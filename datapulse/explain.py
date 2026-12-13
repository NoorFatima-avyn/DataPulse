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


def _finding_text(finding: Finding, attribute: str) -> str:
    value = getattr(finding, attribute, None)
    return value.strip().lower() if isinstance(value, str) else ""


def _deterministic_content(finding: Finding) -> tuple[str, str]:
    category = str(finding.category).strip().lower()
    title = _finding_text(finding, "title")
    detail = _finding_text(finding, "detail")

    if category == "schema":
        if "rename" in title and "possible" in title:
            return (
                "A column may have been renamed, so steps using its old name may no longer find it.",
                "Check reports and scripts that use the previous column name; update them if needed.",
            )
        if "removed" in title or "rename" in title:
            return (
                "A column was removed or renamed, so steps that use its previous name may no longer work.",
                "Check reports and scripts that use the previous column name; update them if needed.",
            )
        if "type" in title or "dtype" in detail:
            return (
                "A column's data format changed, which may affect how it is read or used in calculations.",
                "Confirm the new format is expected and update imports or calculations that use this column.",
            )
        if "added" in title:
            return (
                "A new column was added. Existing reports may not include it unless they are updated.",
                "Confirm the new column is expected; update downstream reports only if they need it.",
            )
        return (
            "The dataset's structure changed, which may affect steps that depend on its columns.",
            "Check the affected reports and scripts to confirm they still match the dataset.",
        )

    if category == "quality":
        if "missing" in title or "null" in title:
            if "increased" in title:
                explanation = (
                    "More entries are blank, so calculations using this field may have less information."
                )
            elif "decreased" in title:
                explanation = (
                    "Fewer entries are blank, so more values are recorded for this field."
                )
            else:
                explanation = (
                    "The number of blank entries changed and may affect calculations using this field."
                )
            return (
                explanation,
                "Check the source of the blank entries and decide whether to correct, fill, or exclude them.",
            )
        if "duplicate" in title:
            if "increased" in title:
                explanation = (
                    "Repeated rows increased and may overstate totals if those repeats are accidental."
                )
            else:
                explanation = (
                    "Repeated rows decreased, which may change totals if those rows were meaningful."
                )
            return (
                explanation,
                "Check whether repeated records are legitimate; remove them only if they are accidental.",
            )
        if "row count" in title or "row-count" in title:
            direction = "increased" if "increased" in title else "decreased"
            return (
                f"The number of records {direction}, so the newer file may cover a different amount of data.",
                "Compare the record count with the expected reporting period and source extract.",
            )
        return (
            "A data-quality measure changed and may affect how complete or reliable the analysis is.",
            "Check the source data and confirm how the affected records should be handled.",
        )

    if category == "drift":
        if "unconfirmed" in title:
            if "numeric" in title:
                change = "in the numeric values"
            elif "categorical" in title:
                change = "in the category mix"
            else:
                change = "in the data pattern"
            if "small sample" in title or "below" in detail:
                return (
                    f"A possible shift {change} was detected, but the samples are too small to confirm it.",
                    "Compare a larger sample or the next dataset version before changing decisions.",
                )
            return (
                f"A possible shift {change} was detected, but the statistical evidence is not "
                "strong enough to confirm it.",
                "Compare another dataset version before changing thresholds or processes.",
            )
        if "rare category" in title:
            return (
                "A few uncommon labels appeared or disappeared; this may reflect rare cases.",
                "Check whether the label changes are expected and whether they affect your reports.",
            )
        if "numeric" in title:
            return (
                "The distribution of numeric values changed, so results based on this field may also change.",
                "Check the source and validate affected thresholds or models against the newer values.",
            )
        if "categorical" in title:
            return (
                "The mix of category labels changed, which may affect reports or models that "
                "compare those groups.",
                "Review which category shares changed and confirm whether the shift is expected.",
            )
        return (
            "A data pattern changed between files and may affect results based on the earlier data.",
            "Check whether the change is expected before relying on results from the newer file.",
        )

    return (
        "A change was detected that may affect analysis using this data.",
        "Review the technical details and confirm whether the change is expected.",
    )


def _safe_issue_type(finding: Finding) -> str:
    """Map finding text to a fixed label without sending the text externally."""
    category = str(finding.category).strip().lower()
    title = _finding_text(finding, "title")

    if category == "schema":
        if any(term in title for term in ("rename", "renamed", "removed")):
            return "column removal or rename"
        if "type" in title:
            return "column type change"
        if "added" in title:
            return "column addition"
        return "other schema change"
    if category == "quality":
        if "missing" in title or "null" in title:
            return "missing values " + (
                "increased" if "increased" in title else "decreased" if "decreased" in title else "changed"
            )
        if "duplicate" in title:
            return "duplicate rows " + (
                "increased" if "increased" in title else "decreased" if "decreased" in title else "changed"
            )
        if "row count" in title or "row-count" in title:
            return "row count " + (
                "increased" if "increased" in title else "decreased" if "decreased" in title else "changed"
            )
        return "other data-quality change"
    if category == "drift":
        if "unconfirmed" in title:
            if "numeric" in title:
                return "unconfirmed numeric distribution shift"
            if "categorical" in title:
                return "unconfirmed categorical distribution shift"
            return "unconfirmed distribution shift"
        if "numeric" in title:
            return "numeric distribution shift"
        if "categorical" in title or "category" in title:
            return "categorical distribution shift"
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
        "Write one concise, plain-language sentence for each detected change, in the same order. "
        "Explain what type of change was detected and why it may matter. Describe risks as "
        "possibilities; do not claim a cause or impact occurred. Do not recommend an action, "
        "repeat technical statistics, or include values, column names, or code. Return only a "
        "JSON array of strings.\n"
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

    _apply_fallbacks(findings)

    try:
        load_dotenv(override=False)
    except OSError:
        return findings

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return findings

    model = os.getenv("GEMINI_MODEL", _DEFAULT_GEMINI_MODEL).strip() or _DEFAULT_GEMINI_MODEL
    explanations = _request_gemini_explanations(findings, api_key, model)
    if explanations is None:
        return findings

    for finding, explanation in zip(findings, explanations):
        finding.explanation = explanation
    return findings


def _apply_fallbacks(findings: list[Finding]) -> list[Finding]:
    for finding in findings:
        finding.explanation, finding.recommended_action = _deterministic_content(finding)
    return findings
