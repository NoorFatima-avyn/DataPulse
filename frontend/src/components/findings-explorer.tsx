"use client";

import { useMemo, useState } from "react";
import type {
  AnalysisReport,
  Finding,
  FindingCategory,
  Severity,
} from "@/lib/api-types";
import { FindingCard } from "@/components/finding-card";

type CategoryFilter = "all" | FindingCategory;
type SeverityFilter = "all" | Severity;

interface CategorizedFinding {
  key: FindingCategory;
  finding: Finding;
}

interface FindingsExplorerProps {
  report: AnalysisReport;
}

const categories: Array<{ value: CategoryFilter; label: string }> = [
  { value: "all", label: "All categories" },
  { value: "schema", label: "Schema" },
  { value: "quality", label: "Quality" },
  { value: "drift", label: "Drift" },
  { value: "other", label: "Other" },
];

const severities: Array<{ value: Severity; label: string }> = [
  { value: "critical", label: "Critical" },
  { value: "warning", label: "Warning" },
  { value: "info", label: "Informational" },
];

export function filterFindings(
  findings: CategorizedFinding[],
  category: CategoryFilter,
  severity: SeverityFilter,
): CategorizedFinding[] {
  return findings.filter(
    ({ key, finding }) =>
      (category === "all" || key === category) &&
      (severity === "all" || finding.severity === severity),
  );
}

export function FindingsExplorer({ report }: FindingsExplorerProps) {
  const [category, setCategory] = useState<CategoryFilter>("all");
  const [severity, setSeverity] = useState<SeverityFilter>("all");
  const findings = useMemo(
    () =>
      (["schema", "quality", "drift", "other"] as const).flatMap((key) =>
        report.findings[key].map((finding) => ({ key, finding })),
      ),
    [report.findings],
  );
  const filteredFindings = filterFindings(findings, category, severity);

  return (
    <section className="section-card findings-panel">
      <div className="section-heading">
        <div>
          <h2 className="section-title">Findings explorer</h2>
          <p className="section-description">
            {report.summary.total_findings} findings returned by the analysis.
          </p>
        </div>
      </div>

      <div
        className="filter-row"
        role="group"
        aria-label="Filter findings by category"
      >
        {categories.map((option) => (
          <button
            className="filter-button"
            type="button"
            key={option.value}
            aria-pressed={category === option.value}
            onClick={() => setCategory(option.value)}
          >
            {option.label}
          </button>
        ))}
      </div>
      <div
        className="filter-row"
        role="group"
        aria-label="Filter findings by severity"
      >
        <button
          className="filter-button"
          type="button"
          aria-pressed={severity === "all"}
          onClick={() => setSeverity("all")}
        >
          All severities
        </button>
        {severities.map((option) => (
          <button
            className="filter-button"
            type="button"
            key={option.value}
            aria-pressed={severity === option.value}
            onClick={() => setSeverity(option.value)}
          >
            {option.label}
          </button>
        ))}
      </div>

      {filteredFindings.length === 0 ? (
        <div className="empty-state" role="status">
          <strong>
            {findings.length === 0
              ? "No findings were reported"
              : "No findings match these filters"}
          </strong>
          <span>
            {findings.length === 0
              ? "The backend returned no schema, quality, drift, or other findings for this comparison."
              : "Try selecting another category or severity."}
          </span>
        </div>
      ) : (
        <div className="finding-list">
          {filteredFindings.map(
            ({ key, finding }, index) => (
              <FindingCard
                key={`${key}-${finding.column ?? "dataset"}-${finding.title}-${index}`}
                finding={finding}
              />
            ),
          )}
        </div>
      )}
    </section>
  );
}
