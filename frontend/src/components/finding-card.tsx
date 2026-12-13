import type { Finding } from "@/lib/api-types";
import { formatValue } from "@/lib/format";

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

function fallbackAction(category: string): string {
  if (category === "schema") {
    return "Check reports and scripts that use the affected columns.";
  }
  if (category === "quality") {
    return "Check the source data and confirm how affected records should be handled.";
  }
  if (category === "drift") {
    return "Check whether the change is expected before relying on results from the newer file.";
  }
  return "Review the technical details and confirm whether the change is expected.";
}

export function FindingCard({ finding }: { finding: Finding }) {
  const severityClass = finding.severity;
  const explanation =
    finding.explanation?.trim() || fallbackExplanation(finding.category);
  const recommendedAction =
    finding.recommended_action?.trim() || fallbackAction(finding.category);
  const technicalDetail = finding.detail?.trim() || "Technical details are not available.";

  return (
    <article className="finding-card">
      <div className="finding-topline">
        <div>
          <h3 className="finding-title">{finding.title || "Data finding"}</h3>
          <div className="finding-meta">
            <span className={`tag ${severityClass}`}>{finding.severity}</span>
            <span className="tag">{finding.category}</span>
            {finding.column && <span className="tag">{finding.column}</span>}
          </div>
        </div>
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
