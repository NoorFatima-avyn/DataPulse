"""Dataset health scoring with deduplication, severity caps, and explainable breakdown."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

from .models import Finding, Severity

WEIGHT_CRITICAL = 15
WEIGHT_WARNING = 5
WEIGHT_INFO = 1

SEVERITY_WEIGHTS: dict[Severity, int] = {
    Severity.CRITICAL: WEIGHT_CRITICAL,
    Severity.WARNING: WEIGHT_WARNING,
    Severity.INFO: WEIGHT_INFO,
}

# Caps prevent minor or moderate issue volume from unfairly forcing the score to zero.
MAX_INFO_DEDUCTION = 10
MAX_WARNING_DEDUCTION = 35
MAX_CRITICAL_DEDUCTION = 100

SEVERITY_CAPS: dict[Severity, int] = {
    Severity.CRITICAL: MAX_CRITICAL_DEDUCTION,
    Severity.WARNING: MAX_WARNING_DEDUCTION,
    Severity.INFO: MAX_INFO_DEDUCTION,
}

SEVERITY_RANK: dict[Severity, int] = {
    Severity.CRITICAL: 3,
    Severity.WARNING: 2,
    Severity.INFO: 1,
}

STATUS_HEALTHY_MIN = 90
STATUS_ATTENTION_MIN = 70
STATUS_DEGRADED_MIN = 40


@dataclass(frozen=True)
class HealthScoreResult:
    """Explainable health score and deduction breakdown for a set of findings."""

    score: int
    status: str
    total_findings: int
    raw_findings_count: int
    duplicate_findings_ignored: int
    critical_count: int
    warning_count: int
    info_count: int
    deductions_by_severity: dict[str, int] = field(default_factory=dict)
    deductions_by_category: dict[str, float] = field(default_factory=dict)
    top_findings: list[Finding] = field(default_factory=list)
    explanation: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize the health score breakdown to JSON-compatible primitives."""
        return asdict(self)


def _health_status(score: int) -> str:
    """Map numeric health score (0-100) to consistent status labels."""
    if score >= STATUS_HEALTHY_MIN:
        return "Healthy"
    if score >= STATUS_ATTENTION_MIN:
        return "Needs Attention"
    if score >= STATUS_DEGRADED_MIN:
        return "Degraded"
    return "Critical"


def _normalize_severity(raw_severity: Any) -> Severity:
    """Validate and coerce severity to Severity enum."""
    if isinstance(raw_severity, Severity):
        return raw_severity
    try:
        return Severity(str(raw_severity).lower())
    except ValueError as exc:
        raise ValueError(f"Unsupported finding severity: {raw_severity!r}") from exc


def _finding_dedup_key(finding: Finding) -> tuple[str, str | None, str]:
    """Build deterministic key identifying equivalent findings."""
    category = str(finding.category).strip().lower()
    column = finding.column.strip().lower() if finding.column is not None else None
    normalized_title = " ".join(str(finding.title).strip().lower().split())
    return (category, column, normalized_title)


def _deduplicate_findings(findings: list[Finding]) -> tuple[list[Finding], int]:
    """Deduplicate equivalent findings, retaining highest severity per unique issue."""
    best_by_key: dict[tuple[str, str | None, str], tuple[int, Finding]] = {}
    for idx, finding in enumerate(findings):
        key = _finding_dedup_key(finding)
        sev = _normalize_severity(finding.severity)
        existing = best_by_key.get(key)
        if existing is None:
            best_by_key[key] = (idx, finding)
            continue

        existing_idx, existing_finding = existing
        existing_sev = _normalize_severity(existing_finding.severity)
        if SEVERITY_RANK[sev] > SEVERITY_RANK[existing_sev]:
            best_by_key[key] = (existing_idx, finding)

    deduplicated = [
        pair[1] for pair in sorted(best_by_key.values(), key=lambda item: item[0])
    ]
    ignored = len(findings) - len(deduplicated)
    return deduplicated, ignored


def _build_explanation(
    score: int,
    status: str,
    counts: dict[Severity, int],
    deductions_by_severity: dict[str, int],
    raw_by_severity: dict[Severity, int],
    duplicates_ignored: int,
    top_findings: list[Finding],
) -> str:
    """Build a concise human-readable summary of how the score was derived."""
    if sum(counts.values()) == 0:
        return "Health score is 100/100 (Healthy): no schema, quality, or drift issues detected."

    parts = [
        f"Health score is {score}/100 ({status}) based on "
        f"{counts[Severity.CRITICAL]} critical (-{deductions_by_severity['critical']} pts), "
        f"{counts[Severity.WARNING]} warning (-{deductions_by_severity['warning']} pts), and "
        f"{counts[Severity.INFO]} informational (-{deductions_by_severity['info']} pts) findings."
    ]

    capped_notes = []
    for sev in (Severity.WARNING, Severity.INFO):
        raw_val = raw_by_severity[sev]
        capped_val = deductions_by_severity[sev.value]
        if raw_val > capped_val:
            capped_notes.append(f"{sev.value} capped at -{capped_val} (from -{raw_val})")
    if capped_notes:
        parts.append("Penalty caps applied: " + "; ".join(capped_notes) + ".")

    if duplicates_ignored > 0:
        parts.append(f"Deduplicated {duplicates_ignored} repeated finding(s).")

    if top_findings:
        top_titles = "; ".join(f"[{f.severity.value.upper()}] {f.title}" for f in top_findings[:3])
        parts.append(f"Top contributors: {top_titles}.")

    return " ".join(parts)


def evaluate_health(findings: Iterable[Finding], *, top_n: int = 5) -> HealthScoreResult:
    """Evaluate findings and return an explainable 0-100 health score breakdown.

    Formula:
        score = clamp(100 - (capped_critical + capped_warning + capped_info), 0, 100)
    where raw penalties use weights 15 (critical), 5 (warning), 1 (info) on
    deduplicated findings, with severity caps: critical <= 100, warning <= 35, info <= 10.
    """
    if findings is None or isinstance(findings, (str, bytes, dict)):
        raise TypeError("findings must be an iterable of Finding objects.")
    if top_n < 1:
        raise ValueError("top_n must be at least 1.")

    finding_list = list(findings)
    for item in finding_list:
        if not isinstance(item, Finding):
            raise TypeError(f"Expected Finding instances, got {type(item).__name__}.")
        _normalize_severity(item.severity)

    deduplicated, duplicates_ignored = _deduplicate_findings(finding_list)

    counts: dict[Severity, int] = {
        Severity.CRITICAL: 0,
        Severity.WARNING: 0,
        Severity.INFO: 0,
    }
    raw_by_severity: dict[Severity, int] = {
        Severity.CRITICAL: 0,
        Severity.WARNING: 0,
        Severity.INFO: 0,
    }
    raw_by_sev_cat: dict[Severity, dict[str, int]] = {
        Severity.CRITICAL: {},
        Severity.WARNING: {},
        Severity.INFO: {},
    }

    for finding in deduplicated:
        sev = _normalize_severity(finding.severity)
        cat = str(finding.category).strip().lower() or "uncategorized"
        weight = SEVERITY_WEIGHTS[sev]
        counts[sev] += 1
        raw_by_severity[sev] += weight
        raw_by_sev_cat[sev][cat] = raw_by_sev_cat[sev].get(cat, 0) + weight

    deductions_by_severity: dict[str, int] = {
        sev.value: min(raw_by_severity[sev], SEVERITY_CAPS[sev])
        for sev in (Severity.CRITICAL, Severity.WARNING, Severity.INFO)
    }

    deductions_by_category: dict[str, float] = {}
    for sev in (Severity.CRITICAL, Severity.WARNING, Severity.INFO):
        raw_sev_total = raw_by_severity[sev]
        if raw_sev_total == 0:
            continue
        capped_sev_total = deductions_by_severity[sev.value]
        scale = capped_sev_total / raw_sev_total
        for cat, raw_cat_val in raw_by_sev_cat[sev].items():
            deductions_by_category[cat] = deductions_by_category.get(cat, 0.0) + (raw_cat_val * scale)

    deductions_by_category = {
        cat: round(val, 2) for cat, val in sorted(deductions_by_category.items())
    }

    total_deduction = sum(deductions_by_severity.values())
    score = max(0, min(100, 100 - total_deduction))
    status = _health_status(score)

    sorted_findings = sorted(
        deduplicated,
        key=lambda f: (
            -SEVERITY_RANK[_normalize_severity(f.severity)],
            -len(f.code_refs),
            str(f.category).lower(),
            str(f.column or "").lower(),
            str(f.title).lower(),
        ),
    )
    top_findings = sorted_findings[:top_n]

    explanation = _build_explanation(
        score=score,
        status=status,
        counts=counts,
        deductions_by_severity=deductions_by_severity,
        raw_by_severity=raw_by_severity,
        duplicates_ignored=duplicates_ignored,
        top_findings=top_findings,
    )

    return HealthScoreResult(
        score=score,
        status=status,
        total_findings=len(deduplicated),
        raw_findings_count=len(finding_list),
        duplicate_findings_ignored=duplicates_ignored,
        critical_count=counts[Severity.CRITICAL],
        warning_count=counts[Severity.WARNING],
        info_count=counts[Severity.INFO],
        deductions_by_severity=deductions_by_severity,
        deductions_by_category=deductions_by_category,
        top_findings=top_findings,
        explanation=explanation,
    )


def health_score(findings: Iterable[Finding]) -> int:
    """Return the integer 0-100 dataset health score for the given findings."""
    return evaluate_health(findings).score
