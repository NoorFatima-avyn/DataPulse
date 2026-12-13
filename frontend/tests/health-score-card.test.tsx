import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { HealthScoreCard } from "@/components/health-score-card";
import type { HealthScore } from "@/lib/api-types";

const scoreWithFindings: HealthScore = {
  score: 75,
  status: "Needs Attention",
  total_findings: 2,
  raw_findings_count: 2,
  duplicate_findings_ignored: 0,
  critical_count: 1,
  warning_count: 1,
  info_count: 0,
  deductions_by_severity: { critical: 15, warning: 10, info: 0 },
  deductions_by_category: { schema: 15, quality: 10 },
  scoring_rules: {
    starting_score: 100,
    weights_by_severity: { critical: 15, warning: 5, info: 1 },
    caps_by_severity: { critical: 100, warning: 35, info: 10 },
    status_thresholds: {
      healthy_min: 90,
      needs_attention_min: 70,
      degraded_min: 40,
    },
    formula: "clamp(starting score - capped severity deductions, 0, starting score)",
  },
  finding_contributions: [
    {
      category: "schema",
      severity: "critical",
      title: "A column was removed",
      recommended_action: "Check downstream reports that use this column.",
    },
    {
      category: "quality",
      severity: "warning",
      title: "Missing values increased",
      recommended_action: "Review the upstream data source.",
    },
  ],
};

function render(health: HealthScore): string {
  return renderToStaticMarkup(createElement(HealthScoreCard, { health }));
}

describe("HealthScoreCard", () => {
  it("keeps the score prominent and expands a reconciled calculation with rules and actions", () => {
    const markup = render(scoreWithFindings);

    expect(markup).toContain("Health score 75 out of 100");
    expect(markup).toContain("<span class=\"score-value\">75</span>");
    expect(markup).toContain("Needs Attention covers scores from 70 to 89");
    expect(markup).toContain("<details class=\"score-details\">");
    expect(markup).toContain("100 − 25 = 75");
    expect(markup).toContain("critical");
    expect(markup).toContain("schema");
    expect(markup).toContain("15 points per finding; cap 100 points");
    expect(markup).toContain("A column was removed");
    expect(markup).toContain("Check downstream reports that use this column.");
    expect(markup).toContain("Missing values increased");
    expect(markup).toContain("Review the upstream data source.");
  });

  it("shows a zero-deduction calculation and empty-findings explanation", () => {
    const health: HealthScore = {
      ...scoreWithFindings,
      score: 100,
      status: "Healthy",
      total_findings: 0,
      raw_findings_count: 0,
      critical_count: 0,
      warning_count: 0,
      info_count: 0,
      deductions_by_severity: { critical: 0, warning: 0, info: 0 },
      deductions_by_category: {},
      finding_contributions: [],
    };

    const markup = render(health);

    expect(markup).toContain("100 − 0 = 100");
    expect(markup).toContain("No category deductions.");
    expect(markup).toContain("No findings contributed; no score deductions were applied.");
  });

  it("falls back gracefully for nullable score details and avoids inconsistent deductions", () => {
    const nullableHealth: HealthScore = {
      ...scoreWithFindings,
      score: null,
      status: null,
      scoring_rules: null,
      deductions_by_severity: null,
      deductions_by_category: null,
      finding_contributions: null,
    };
    const nullableMarkup = render(nullableHealth);

    expect(nullableMarkup).toContain("Health score unavailable");
    expect(nullableMarkup).toContain("Status unavailable");
    expect(nullableMarkup).toContain("A complete scoring breakdown is not available");

    const inconsistentMarkup = render({
      ...scoreWithFindings,
      score: 74,
    });
    expect(inconsistentMarkup).toContain("A complete scoring breakdown is not available");
    expect(inconsistentMarkup).not.toContain("100 − 25 =");
  });

  it("does not present engine deductions as the basis for an overridden score", () => {
    const markup = render({ ...scoreWithFindings, score: 88, score_overridden: true });

    expect(markup).toContain("This score was manually overridden");
    expect(markup).not.toContain("100 − 25 =");
    expect(markup).not.toContain("Deductions by severity");
  });
});
