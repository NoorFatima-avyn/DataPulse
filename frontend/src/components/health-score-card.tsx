import type {
  HealthScore,
  ScoreFindingContribution,
  ScoringRules,
} from "@/lib/api-types";

interface HealthScoreCardProps {
  health: HealthScore;
}

const severityOrder = ["critical", "warning", "info"];
const numberFormatter = new Intl.NumberFormat(undefined, {
  maximumFractionDigits: 2,
});

function isFiniteNumber(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function formatPoints(value: number): string {
  return numberFormatter.format(value);
}

function statusExplanation(
  status: string | null,
  rules: ScoringRules | null,
): string {
  if (!status) return "The health status is not available.";
  if (!rules) {
    return `The engine marked this dataset as ${status}. Review the findings and their recommended actions.`;
  }

  const { healthy_min, needs_attention_min, degraded_min } = rules.status_thresholds;
  switch (status.toLowerCase()) {
    case "healthy":
      return `Healthy means a score of ${healthy_min} or higher. Continue routine data checks.`;
    case "needs attention":
      return `Needs Attention covers scores from ${needs_attention_min} to ${healthy_min - 1}. Review the findings and recommended actions.`;
    case "degraded":
      return `Degraded covers scores from ${degraded_min} to ${needs_attention_min - 1}. Address higher-severity findings first.`;
    case "critical":
      return `Critical means a score below ${degraded_min}. Review and address the listed findings before relying on this dataset.`;
    default:
      return `The engine marked this dataset as ${status}. Review the findings and their recommended actions.`;
  }
}

function orderedEntries(
  values: Record<string, number> | null | undefined,
): Array<[string, number]> {
  if (!values) return [];
  const keys = [
    ...severityOrder.filter((severity) => Object.hasOwn(values, severity)),
    ...Object.keys(values).filter((key) => !severityOrder.includes(key)).sort(),
  ];
  return keys
    .map((key) => [key, values[key]] as [string, number])
    .filter(([, value]) => Number.isFinite(value));
}

function categoryEntries(
  values: Record<string, number> | null | undefined,
): Array<[string, number]> {
  if (!values) return [];
  return Object.entries(values)
    .filter(([, value]) => Number.isFinite(value))
    .sort(([left], [right]) => left.localeCompare(right));
}

function renderContributor(contribution: ScoreFindingContribution, index: number) {
  const action =
    contribution.recommended_action?.trim() ||
    "Review this finding in the findings list and choose the appropriate next step.";

  return (
    <li className="score-contributor" key={`${contribution.category}-${contribution.title}-${index}`}>
      <div>
        <strong>{contribution.title || "Untitled finding"}</strong>
        <span className="score-contributor-meta">
          {contribution.severity} · {contribution.category}
        </span>
      </div>
      <p>{action}</p>
    </li>
  );
}

export function HealthScoreCard({ health }: HealthScoreCardProps) {
  const score =
    isFiniteNumber(health.score) ? Math.max(0, Math.min(100, health.score)) : null;
  const scoreForRing = score ?? 0;
  const status =
    typeof health.status === "string" && health.status.trim()
      ? health.status.trim()
      : null;
  const rules = health.scoring_rules ?? null;
  const severityEntries = orderedEntries(health.deductions_by_severity);
  const categoryRows = categoryEntries(health.deductions_by_category);
  const contributors = health.finding_contributions ?? [];
  const startingScore = rules?.starting_score;
  const totalDeduction = severityEntries.reduce((total, [, value]) => total + value, 0);
  const calculatedScore =
    isFiniteNumber(startingScore) && severityEntries.length > 0
      ? Math.max(0, Math.min(startingScore, startingScore - totalDeduction))
      : null;
  const categoryDeductionTotal = categoryRows.reduce((total, [, value]) => total + value, 0);
  const reconciles =
    !health.score_overridden &&
    score !== null &&
    calculatedScore === score &&
    severityEntries.length > 0 &&
    (categoryRows.length > 0 || totalDeduction === 0) &&
    Math.abs(categoryDeductionTotal - totalDeduction) < 0.001;
  const canShowBreakdown = Boolean(rules && reconciles);
  const severityWeights = rules ? orderedEntries(rules.weights_by_severity) : [];
  const severityCaps = rules ? orderedEntries(rules.caps_by_severity) : [];

  return (
    <section className="score-card" aria-label="Dataset health score">
      <div
        className="score-ring"
        style={{
          background: `conic-gradient(var(--accent) ${scoreForRing * 3.6}deg, var(--track) 0deg)`,
        }}
        role="img"
        aria-label={
          score === null
            ? "Health score unavailable"
            : `Health score ${score} out of 100`
        }
      >
        <div className="score-ring-inner">
          <span className="score-value">{score === null ? "—" : score}</span>
          <span className="score-denominator">out of 100</span>
        </div>
      </div>
      <p className="score-caption">Dataset health</p>
      <span className="status-pill">{status ?? "Status unavailable"}</span>
      <p className="score-explanation">{statusExplanation(status, rules)}</p>

      <details className="score-details">
        <summary>How this score was calculated</summary>
        {health.score_overridden ? (
          <p className="score-detail-note">
            This score was manually overridden. Engine deductions do not determine the displayed score.
          </p>
        ) : canShowBreakdown && rules && score !== null && calculatedScore !== null ? (
          <div className="score-details-content">
            <div className="score-math" aria-label="Score calculation">
              <div>
                <span>Starting score</span>
                <strong>{formatPoints(rules.starting_score)}</strong>
              </div>
              <div>
                <span>Total deductions</span>
                <strong>{formatPoints(totalDeduction)}</strong>
              </div>
              <div>
                <span>Final score</span>
                <strong>{formatPoints(score)}</strong>
              </div>
            </div>
            <p className="score-calculation">
              {formatPoints(rules.starting_score)} − {formatPoints(totalDeduction)} ={" "}
              {formatPoints(calculatedScore)}
              {calculatedScore !== rules.starting_score - totalDeduction && " (clamped)"}
            </p>
            <p className="score-detail-note">
              {rules.formula}
            </p>

            <h3>Deductions by severity</h3>
            <dl className="score-deduction-list">
              {severityEntries.map(([severity, deduction]) => (
                <div key={severity}>
                  <dt>{severity}</dt>
                  <dd>{formatPoints(deduction)} points</dd>
                </div>
              ))}
            </dl>

            <h3>Deductions by category</h3>
            {categoryRows.length > 0 ? (
              <dl className="score-deduction-list">
                {categoryRows.map(([category, deduction]) => (
                  <div key={category}>
                    <dt>{category}</dt>
                    <dd>{formatPoints(deduction)} points</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="score-detail-note">No category deductions.</p>
            )}

            <h3>Scoring rules used</h3>
            <dl className="score-deduction-list">
              {severityWeights.map(([severity, weight]) => {
                const cap = severityCaps.find(([key]) => key === severity)?.[1];
                return (
                  <div key={severity}>
                    <dt>{severity}</dt>
                    <dd>
                      {formatPoints(weight)} points per finding
                      {cap === undefined ? "" : `; cap ${formatPoints(cap)} points`}
                    </dd>
                  </div>
                );
              })}
            </dl>
            <p className="score-detail-note">
              Status ranges: Healthy ≥ {rules.status_thresholds.healthy_min}; Needs Attention ≥{" "}
              {rules.status_thresholds.needs_attention_min}; Degraded ≥{" "}
              {rules.status_thresholds.degraded_min}; Critical below{" "}
              {rules.status_thresholds.degraded_min}.
            </p>

            <h3>Findings contributing to the score</h3>
            {contributors.length > 0 ? (
              <ul className="score-contributors">
                {contributors.map(renderContributor)}
              </ul>
            ) : (
              <p className="score-detail-note">
                No findings contributed; no score deductions were applied.
              </p>
            )}
          </div>
        ) : (
          <p className="score-detail-note">
            A complete scoring breakdown is not available, so deductions are not shown.
          </p>
        )}
      </details>
    </section>
  );
}
