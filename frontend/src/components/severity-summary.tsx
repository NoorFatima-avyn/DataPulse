import type { ReportSummary } from "@/lib/api-types";

interface SeveritySummaryProps {
  summary: ReportSummary;
}

export function SeveritySummary({ summary }: SeveritySummaryProps) {
  const severities = [
    { label: "Critical", count: summary.critical_count, className: "" },
    { label: "Warning", count: summary.warning_count, className: "warning" },
    { label: "Informational", count: summary.info_count, className: "info" },
  ];

  return (
    <section className="section-card severity-panel">
      <div className="section-heading">
        <div>
          <h2 className="section-title">Findings overview</h2>
          <p className="section-description">
            Severity counts from this analysis report.
          </p>
        </div>
        <span className="tag">{summary.total_findings} total</span>
      </div>
      <div className="severity-grid">
        {severities.map((severity) => (
          <div className="severity-tile" key={severity.label}>
            <span className="severity-label">
              <span className={`severity-dot ${severity.className}`} aria-hidden="true" />
              {severity.label}
            </span>
            <strong className="severity-count">{severity.count}</strong>
          </div>
        ))}
      </div>
      <p className="headline">{summary.headline}</p>
    </section>
  );
}
