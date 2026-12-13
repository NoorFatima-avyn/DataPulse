"""Dataset health scoring with deduplication, severity caps, and explainable breakdown."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from typing import Any

from .models import Finding, Severity

STARTING_SCORE = 100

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
class ScoringRules:
    """The weights, caps, and status thresholds used by the scoring engine."""

    starting_score: int
    weights_by_severity: dict[str, int]
    caps_by_severity: dict[str, int]
    status_thresholds: dict[str, int]
    formula: str


@dataclass(frozen=True)
class ScoreFindingContribution:
    """A deduplicated finding included in the score calculation."""

    category: str
    severity: Severity
    title: str
    recommended_action: str | None = None


def _scoring_rules() -> ScoringRules:
    return ScoringRules(
        starting_score=STARTING_SCORE,
        weights_by_severity={
            severity.value: SEVERITY_WEIGHTS[severity]
            for severity in (Severity.CRITICAL, Severity.WARNING, Severity.INFO)
        },
        caps_by_severity={
            severity.value: SEVERITY_CAPS[severity]
            for severity in (Severity.CRITICAL, Severity.WARNING, Severity.INFO)
        },
        status_thresholds={
            "healthy_min": STATUS_HEALTHY_MIN,
            "needs_attention_min": STATUS_ATTENTION_MIN,
            "degraded_min": STATUS_DEGRADED_MIN,
        },
        formula="clamp(starting score - capped severity deductions, 0, starting score)",
    )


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
    scoring_rules: ScoringRules = field(default_factory=_scoring_rules)
    finding_contributions: list[ScoreFindingContribution] = field(default_factory=list)
    score_overridden: bool = False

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


def _reconcile_category_deductions(
    raw_by_severity: dict[Severity, int],
    raw_by_severity_category: dict[Severity, dict[str, int]],
    deductions_by_severity: dict[str, int],
) -> dict[str, float]:
    """Round proportional category shares to cents while preserving the total exactly."""
    exact_by_category: dict[str, Fraction] = {}
    for severity, category_points in raw_by_severity_category.items():
        raw_total = raw_by_severity[severity]
        if raw_total == 0:
            continue
        capped_total = deductions_by_severity[severity.value]
        for category, raw_points in category_points.items():
            exact_by_category[category] = exact_by_category.get(category, Fraction()) + Fraction(
                raw_points * capped_total,
                raw_total,
            )

    if not exact_by_category:
        return {}

    cents_by_category: dict[str, int] = {}
    remainders: dict[str, Fraction] = {}
    for category, points in exact_by_category.items():
        exact_cents = points * 100
        whole_cents = exact_cents.numerator // exact_cents.denominator
        cents_by_category[category] = whole_cents
        remainders[category] = exact_cents - whole_cents

    remaining_cents = sum(deductions_by_severity.values()) * 100 - sum(cents_by_category.values())
    for category in sorted(exact_by_category, key=lambda item: (-remainders[item], item))[
        :remaining_cents
    ]:
        cents_by_category[category] += 1

    return {
        category: cents_by_category[category] / 100
        for category in sorted(cents_by_category)
    }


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

    deductions_by_category = _reconcile_category_deductions(
        raw_by_severity,
        raw_by_sev_cat,
        deductions_by_severity,
    )

    total_deduction = sum(deductions_by_severity.values())
    score = max(0, min(STARTING_SCORE, STARTING_SCORE - total_deduction))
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
    finding_contributions = [
        ScoreFindingContribution(
            category=str(finding.category).strip().lower() or "uncategorized",
            severity=_normalize_severity(finding.severity),
            title=str(finding.title),
            recommended_action=finding.recommended_action,
        )
        for finding in sorted_findings
    ]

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
        scoring_rules=_scoring_rules(),
        finding_contributions=finding_contributions,
    )


def health_score(findings: Iterable[Finding]) -> int:
    """Return the integer 0-100 dataset health score for the given findings."""
    return evaluate_health(findings).score
