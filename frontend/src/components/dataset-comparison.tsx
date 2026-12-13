"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type {
  AnalysisReport,
  DatasetComparison as DatasetComparisonData,
} from "@/lib/api-types";
import { formatBytes, formatNumber } from "@/lib/format";

interface DatasetComparisonProps {
  report: AnalysisReport;
}

interface ComparisonMetric {
  label: string;
  older: number;
  newer: number;
  delta: number;
}

function comparisonMetrics(
  comparison: DatasetComparisonData,
): ComparisonMetric[] {
  return [
    {
      label: "Rows",
      older: comparison.row_count_old,
      newer: comparison.row_count_new,
      delta: comparison.row_count_delta,
    },
    {
      label: "Columns",
      older: comparison.column_count_old,
      newer: comparison.column_count_new,
      delta: comparison.column_count_delta,
    },
    {
      label: "Duplicate rows",
      older: comparison.duplicate_rows_old,
      newer: comparison.duplicate_rows_new,
      delta: comparison.duplicate_rows_delta,
    },
    {
      label: "Missing cells",
      older: comparison.missing_cells_old,
      newer: comparison.missing_cells_new,
      delta: comparison.missing_cells_delta,
    },
  ];
}

export function DatasetComparison({ report }: DatasetComparisonProps) {
  const comparison = report.datasets.comparison;
  const olderProfile = report.datasets.old;
  const newerProfile = report.datasets.new;
  const chartData =
    olderProfile && newerProfile
      ? olderProfile.columns.flatMap((olderColumn) => {
          const newerColumn = newerProfile.columns.find(
            (column) => column.name === olderColumn.name,
          );
          const olderMean = olderColumn.numeric_stats?.mean;
          const newerMean = newerColumn?.numeric_stats?.mean;
          if (
            olderColumn.logical_type !== "numeric" ||
            newerColumn?.logical_type !== "numeric" ||
            olderMean == null ||
            newerMean == null ||
            !Number.isFinite(olderMean) ||
            !Number.isFinite(newerMean)
          ) {
            return [];
          }
          return [
            {
              column: olderColumn.name,
              before: olderMean,
              after: newerMean,
            },
          ];
        })
      : [];

  return (
    <section className="section-card comparison-panel">
      <div className="section-heading">
        <div>
          <h2 className="section-title">Dataset comparison</h2>
          <p className="section-description">
            Profile and numeric mean values from the uploaded versions.
          </p>
        </div>
      </div>

      {!comparison ? (
        <div className="chart-empty">Dataset comparison metrics are unavailable.</div>
      ) : (
        <div className="comparison-grid">
          <div className="metric-grid">
            {comparisonMetrics(comparison).map((metric) => (
              <div className="metric-tile" key={metric.label}>
                <span className="metric-label">{metric.label}</span>
                <div className="metric-value-row">
                  <span className="metric-value">
                    {formatNumber(metric.older)} <span aria-hidden="true">→</span>{" "}
                    {formatNumber(metric.newer)}
                  </span>
                  <span className="metric-delta">
                    Δ {metric.delta > 0 ? "+" : ""}
                    {formatNumber(metric.delta)}
                  </span>
                </div>
              </div>
            ))}
            {olderProfile && newerProfile && (
              <div className="metric-tile">
                <span className="metric-label">Memory use</span>
                <div className="metric-value-row">
                  <span className="metric-value">
                    {formatBytes(olderProfile.memory_bytes)}{" "}
                    <span aria-hidden="true">→</span>{" "}
                    {formatBytes(newerProfile.memory_bytes)}
                  </span>
                </div>
              </div>
            )}
          </div>

          <div className="chart-wrap" aria-label="Numeric column mean comparison">
            {chartData.length === 0 ? (
              <div className="chart-empty">
                No columns have numeric mean values in both dataset profiles.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height={240}>
                <BarChart
                  data={chartData}
                  margin={{ top: 10, right: 12, bottom: 4, left: -12 }}
                >
                  <CartesianGrid
                    stroke="var(--border)"
                    strokeDasharray="3 5"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="column"
                    tick={{ fill: "var(--secondary)", fontSize: 11 }}
                    axisLine={{ stroke: "var(--border)" }}
                    tickLine={false}
                  />
                  <YAxis
                    tick={{ fill: "var(--secondary)", fontSize: 10 }}
                    axisLine={false}
                    tickLine={false}
                    width={48}
                  />
                  <Tooltip
                    contentStyle={{
                      background: "var(--card)",
                      border: "1px solid var(--border-light)",
                      borderRadius: "0.65rem",
                      color: "var(--text)",
                    }}
                    formatter={(value) => [formatNumber(Number(value))]}
                  />
                  <Bar
                    dataKey="before"
                    name="Older mean"
                    fill="var(--before)"
                    radius={[4, 4, 0, 0]}
                  />
                  <Bar
                    dataKey="after"
                    name="Newer mean"
                    fill="var(--accent)"
                    radius={[4, 4, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
