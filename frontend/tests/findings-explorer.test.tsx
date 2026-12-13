import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  filterFindings,
  FindingsExplorer,
} from "@/components/findings-explorer";
import type {
  AnalysisReport,
  Finding,
  FindingCategory,
  Severity,
} from "@/lib/api-types";

interface FindingEntry {
  key: FindingCategory;
  finding: Finding;
}

function entry(
  key: FindingCategory,
  severity: Severity,
  title: string,
): FindingEntry {
  return {
    key,
    finding: {
      category: key,
      severity,
      column: null,
      title,
      detail: `${title} details`,
      code_refs: [],
    },
  };
}

const findings = [
  entry("drift", "warning", "First drift warning"),
  entry("schema", "critical", "Removed column"),
  entry("quality", "warning", "Missing values increased"),
  entry("drift", "info", "Small distribution change"),
];

function reportWithFindings(): AnalysisReport {
  return {
    metadata: {
      tool: "DataPulse",
      version: "1",
      report_format_version: "1",
      generated_at: "2026-12-13T00:00:00Z",
      old_dataset: "older.csv",
      new_dataset: "newer.csv",
      code_sources: [],
    },
    summary: {
      health_score: 100,
      overall_status: "Healthy",
      total_findings: findings.length,
      critical_count: 1,
      warning_count: 2,
      info_count: 1,
      affected_code_findings_count: 0,
      total_code_references: 0,
      headline: "Findings are available.",
      recommended_actions: [],
    },
    health: {
      score: 100,
      status: "Healthy",
      total_findings: findings.length,
      raw_findings_count: findings.length,
      duplicate_findings_ignored: 0,
      critical_count: 1,
      warning_count: 2,
      info_count: 1,
    },
    datasets: { old: null, new: null, comparison: null },
    findings: {
      schema: findings
        .filter(({ key }) => key === "schema")
        .map(({ finding }) => finding),
      quality: findings
        .filter(({ key }) => key === "quality")
        .map(({ finding }) => finding),
      drift: findings
        .filter(({ key }) => key === "drift")
        .map(({ finding }) => finding),
      other: [],
    },
    code_impact: {
      analyzed: false,
      affected_columns: [],
      total_references: 0,
      impacts: [],
    },
  };
}

describe("filterFindings", () => {
  it("filters by severity without changing the existing finding order", () => {
    const filtered = filterFindings(findings, "all", "warning");

    expect(filtered.map(({ finding }) => finding.title)).toEqual([
      "First drift warning",
      "Missing values increased",
    ]);
  });

  it("applies category and severity filters together", () => {
    const filtered = filterFindings(findings, "drift", "info");

    expect(filtered.map(({ finding }) => finding.title)).toEqual([
      "Small distribution change",
    ]);
  });

  it("returns all entries in input order when both filters are set to all", () => {
    expect(filterFindings(findings, "all", "all")).toEqual(findings);
  });

  it("exposes category and severity filters as named accessible groups", () => {
    const markup = renderToStaticMarkup(
      createElement(FindingsExplorer, { report: reportWithFindings() }),
    );

    expect(markup).toContain(
      'role="group" aria-label="Filter findings by category"',
    );
    expect(markup).toContain(
      'role="group" aria-label="Filter findings by severity"',
    );
    expect(markup).toContain('aria-pressed="true">All categories</button>');
    expect(markup).toContain('aria-pressed="true">All severities</button>');
  });
});
