import type { Finding, Severity } from "@/lib/api-types";
import { formatValue } from "@/lib/format";

const severityLabels: Record<Severity, string> = {
  critical: "Critical",
  warning: "Warning",
  info: "Informational",
};

const severityMarkers: Record<Severity, string> = {
  critical: "!",
  warning: "!",
  info: "i",
};

function fallbackExplanation(category: string): string {
  if (category === "schema") {
    return "The dataset structure changed, which may affect steps that depend on its columns.";
  }
  if (category === "quality") {
    return "A data-quality measure changed and may affect how complete or reliable the analysis is.";
  }
  if (category === "drift") {
    return "A data pattern changed and may affect results based on the earlier data.";
  }
  return "A dataset change was detected. Review the details before relying on the results.";
}

export function FindingCard({ finding }: { finding: Finding }) {
  const severity = finding.severity;
  const explanation =
    finding.explanation?.trim() || fallbackExplanation(finding.category);
  const recommendedAction =
    finding.recommended_action?.trim() ||
    "No recommended action was provided by the analysis.";
  const technicalDetail = finding.detail?.trim() || "Technical details are not available.";

  return (
    <article className={`finding-card finding-card--${severity}`}>
      <div className="finding-topline">
        <div className="finding-heading">
          <span className={`severity-badge severity-badge--${severity}`}>
            <span
              className={`severity-marker severity-marker--${severity}`}
              aria-hidden="true"
            >
              {severityMarkers[severity]}
            </span>
            {severityLabels[severity]}
          </span>
          <h3 className="finding-title">{finding.title || "Data finding"}</h3>
        </div>
      </div>
      <div className="finding-meta">
        <span className="tag">{finding.category}</span>
        {finding.column && <span className="tag">{finding.column}</span>}
      </div>
      <section className="finding-plain-language" aria-label="Plain-language explanation">
        <h4>What changed and why it matters</h4>
        <p>{explanation}</p>
      </section>
      <section className="finding-recommended-action" aria-label="Recommended action">
        <h4>Recommended action</h4>
        <p>{recommendedAction}</p>
      </section>
      <details className="finding-technical">
        <summary>Technical details</summary>
        <p className="finding-copy">{technicalDetail}</p>
        <div className="finding-values">
          <div className="value-box">
            <span>Before</span>
            <code>{formatValue(finding.old_value)}</code>
          </div>
          <div className="value-box">
            <span>After</span>
            <code>{formatValue(finding.new_value)}</code>
          </div>
        </div>
      </details>
      {finding.code_refs.map((reference, index) => (
        <div className="code-reference" key={`${reference.line}-${index}`}>
          <span className="code-reference-label">
            Code reference · line {reference.line}
          </span>
          <pre>{reference.snippet}</pre>
        </div>
      ))}
    </article>
  );
}
