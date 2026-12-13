import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { DatasetComparison } from "@/components/dataset-comparison";
import type {
  AnalysisReport,
  ColumnProfile,
  DatasetProfile,
} from "@/lib/api-types";

function numericColumn(
  name: string,
  mean: number | null,
  count = 10,
  dtype = "float64",
): ColumnProfile {
  return {
    name,
    dtype,
    logical_type: "numeric",
    non_null_count: count,
    missing_count: 0,
    missing_pct: 0,
    unique_count: count,
    memory_bytes: count * 8,
    numeric_stats: {
      count,
      mean,
      median: mean,
      std: 0,
      min: mean,
      q25: mean,
      q50: mean,
      q75: mean,
      max: mean,
    },
    categorical_stats: null,
  };
}

function categoricalColumn(name: string): ColumnProfile {
  return {
    name,
    dtype: "object",
    logical_type: "categorical",
    non_null_count: 10,
    missing_count: 0,
    missing_pct: 0,
    unique_count: 2,
    memory_bytes: 80,
    numeric_stats: null,
    categorical_stats: null,
  };
}

function profile(columns: ColumnProfile[]): DatasetProfile {
  return {
    row_count: 10,
    column_count: columns.length,
    duplicate_row_count: 1,
    duplicate_row_pct: 10,
    total_missing_count: 2,
    total_missing_pct: 2,
    memory_bytes: 1024,
    columns,
  };
}

function createReport(
  oldColumns: ColumnProfile[],
  newColumns: ColumnProfile[],
): AnalysisReport {
  return {
    metadata: {
      tool: "DataPulse",
      version: "1",
      report_format_version: "1",
      generated_at: "2026-12-13T00:00:00Z",
      old_dataset: "customers-old.csv",
      new_dataset: "customers-new.csv",
      code_sources: [],
    },
    summary: {
      health_score: 100,
      overall_status: "Healthy",
      total_findings: 0,
      critical_count: 0,
      warning_count: 0,
      info_count: 0,
      affected_code_findings_count: 0,
      total_code_references: 0,
      headline: "No issues",
      recommended_actions: [],
    },
    health: {
      score: 100,
      status: "Healthy",
      total_findings: 0,
      raw_findings_count: 0,
      duplicate_findings_ignored: 0,
      critical_count: 0,
      warning_count: 0,
      info_count: 0,
    },
    datasets: {
      old: profile(oldColumns),
      new: profile(newColumns),
      comparison: {
        row_count_old: 10,
        row_count_new: 12,
        row_count_delta: 2,
        column_count_old: oldColumns.length,
        column_count_new: newColumns.length,
        column_count_delta: newColumns.length - oldColumns.length,
        duplicate_rows_old: 1,
        duplicate_rows_new: 2,
        duplicate_rows_delta: 1,
        missing_cells_old: 2,
        missing_cells_new: 3,
        missing_cells_delta: 1,
        memory_bytes_old: 1024,
        memory_bytes_new: 2048,
      },
    },
    findings: { schema: [], quality: [], drift: [], other: [] },
    code_impact: {
      analyzed: false,
      affected_columns: [],
      total_references: 0,
      impacts: [],
    },
  };
}

function render(report: AnalysisReport): string {
  return renderToStaticMarkup(
    createElement(DatasetComparison, { report }),
  );
}

describe("DatasetComparison", () => {
  it("uses a separate zero-centered scale for each column and labels old/new values", () => {
    const markup = render(
      createReport(
        [
          numericColumn("temperature", -20),
          numericColumn("revenue", 1.2e15),
          numericColumn("zero", 0),
        ],
        [
          numericColumn("temperature", 0),
          numericColumn("revenue", 1.5e15),
          numericColumn("zero", 0),
        ],
      ),
    );

    expect(markup).toContain("numeric-comparison-grid");
    expect(markup.match(/class="numeric-comparison-card"/g)).toHaveLength(3);
    expect(markup).toContain("customers-old.csv mean");
    expect(markup).toContain("customers-new.csv mean");
    expect(markup).toContain("temperature");
    expect(markup).toContain("revenue");
    expect(markup).toContain("-20");
    expect(markup).toContain("1.5E15");
    expect(markup).toContain('title="Mean for customers-old.csv: -20"');
    expect(markup).toContain('style="left:0%;width:50%"');
    expect(markup).toContain('style="left:50%;width:0%"');
    expect(markup).toContain("Both means are zero");
    expect(markup).toContain("Each column has its own zero-centered scale");
    expect(markup).toContain("Unit metadata is not included");
    expect(markup).toContain("float64");
  });

  it("formats finite negative, zero, tiny, and very large means without overflowing the layout", () => {
    const markup = render(
      createReport(
        [
          numericColumn("negative", -12.5),
          numericColumn("tiny", 1.2e-20),
          numericColumn("large", 1.234567890123e25),
          numericColumn("constant_zero", 0),
        ],
        [
          numericColumn("negative", 0),
          numericColumn("tiny", -2.5e-20),
          numericColumn("large", 1.5e25),
          numericColumn("constant_zero", 0),
        ],
      ),
    );

    expect(markup).toContain("-12.5");
    expect(markup).toContain("Both means are zero");
    expect(markup).toMatch(/1\.2E[+-]?20/i);
    expect(markup).toMatch(/1\.234568E\+?25/i);
  });

  it("omits numeric comparisons with missing, null, non-finite, or empty means", () => {
    const markup = render(
      createReport(
        [
          numericColumn("null-mean", null),
          numericColumn("no-values", 0, 0),
          numericColumn("non-finite", Number.NaN),
          categoricalColumn("region"),
        ],
        [
          numericColumn("null-mean", 4),
          numericColumn("no-values", 0, 0),
          numericColumn("non-finite", 2),
          categoricalColumn("region"),
        ],
      ),
    );

    expect(markup).toContain(
      "No shared numeric columns have finite means in both dataset profiles.",
    );
    expect(markup).not.toContain("class=\"numeric-comparison-card\"");
    expect(markup).not.toContain("null-mean");
    expect(markup).not.toContain("non-finite");
    expect(markup).not.toContain("no-values");
  });

  it("shows a clear empty state when neither profile has numeric columns", () => {
    const markup = render(
      createReport(
        [categoricalColumn("region")],
        [categoricalColumn("region")],
      ),
    );

    expect(markup).toContain(
      "No shared numeric columns have finite means in both dataset profiles.",
    );
    expect(markup).not.toContain("numeric-comparison-card");
  });
});
