import type { CodeImpact, ReportMetadata } from "@/lib/api-types";

interface CodeImpactSectionProps {
  impact: CodeImpact;
  metadata: ReportMetadata;
}

export function CodeImpactSection({
  impact,
  metadata,
}: CodeImpactSectionProps) {
  return (
    <section className="section-card impact-panel">
      <div className="section-heading">
        <div>
          <h2 className="section-title">Code impact</h2>
          <p className="section-description">
            References found in the optional uploaded code.
          </p>
        </div>
      </div>

      {!impact.analyzed ? (
        <div className="empty-state">
          <strong>No code file analyzed</strong>
          <span>Add a Python file or notebook to a future analysis to trace impacted columns.</span>
        </div>
      ) : impact.impacts.length === 0 ? (
        <div className="empty-state">
          <strong>No impacted references found</strong>
          <span>
            The uploaded code was analyzed, but the report contains no impacted code references.
          </span>
        </div>
      ) : (
        <>
          {metadata.code_sources.length > 0 && (
            <p className="report-meta">
              Analyzed source{metadata.code_sources.length === 1 ? "" : "s"}:{" "}
              {metadata.code_sources.join(", ")}
            </p>
          )}
          <ul className="impact-list">
            {impact.impacts.map((item, index) => (
              <li
                className="impact-item"
                key={`${item.category}-${item.column ?? "dataset"}-${index}`}
              >
                <strong>
                  {item.column ?? "Dataset"} · {item.severity} · {item.category}
                </strong>
                <span>{item.title}</span>
                {item.code_refs.map((reference, referenceIndex) => (
                  <div
                    className="code-reference"
                    key={`${reference.line}-${referenceIndex}`}
                  >
                    <span className="code-reference-label">
                      Line {reference.line}
                    </span>
                    <pre>{reference.snippet}</pre>
                  </div>
                ))}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
