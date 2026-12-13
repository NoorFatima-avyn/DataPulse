"use client";

import type {
  AnalysisReport,
  ColumnProfile,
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

interface NumericComparison {
  column: string;
  dtype: string;
  older: number;
  newer: number;
}

const standardMeanFormatter = new Intl.NumberFormat(undefined, {
  maximumSignificantDigits: 7,
});
const scientificMeanFormatter = new Intl.NumberFormat(undefined, {
  notation: "scientific",
  maximumSignificantDigits: 7,
});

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

function finiteMean(column: ColumnProfile | undefined): number | null {
  const stats = column?.numeric_stats;
  const mean = stats?.mean;
  if (
    column?.logical_type !== "numeric" ||
    !stats ||
    !Number.isFinite(stats.count) ||
    stats.count <= 0 ||
    mean == null ||
    !Number.isFinite(mean)
  ) {
    return null;
  }
  return mean;
}

function numericComparisons(
  olderColumns: ColumnProfile[] | undefined,
  newerColumns: ColumnProfile[] | undefined,
): NumericComparison[] {
  if (!olderColumns || !newerColumns) return [];

  return olderColumns.flatMap((olderColumn) => {
    const newerColumn = newerColumns.find(
      (column) => column.name === olderColumn.name,
    );
    const olderMean = finiteMean(olderColumn);
    const newerMean = finiteMean(newerColumn);
    if (olderMean === null || newerMean === null || !newerColumn) return [];

    return [{
      column: olderColumn.name,
      dtype: olderColumn.dtype,
      older: olderMean,
      newer: newerMean,
    }];
  });
}

function formatMean(value: number): string {
  const normalized = value === 0 ? 0 : value;
  const magnitude = Math.abs(normalized);
  if (normalized !== 0 && (magnitude < 0.0001 || magnitude >= 1e12)) {
    return scientificMeanFormatter.format(normalized);
  }
  return standardMeanFormatter.format(normalized);
}

function datasetLabel(name: string | null | undefined, fallback: string): string {
  return name?.trim() || fallback;
}

function ComparisonBars({
  comparison,
  olderLabel,
  newerLabel,
}: {
  comparison: NumericComparison;
  olderLabel: string;
  newerLabel: string;
}) {
  const scale = Math.max(
    Math.abs(comparison.older),
    Math.abs(comparison.newer),
  );
  const bars = [
    { value: comparison.older, kind: "older" },
    { value: comparison.newer, kind: "newer" },
  ];

  return (
    <div
      className="comparison-bars"
      aria-hidden="true"
      title={`${olderLabel} mean: ${formatMean(comparison.older)}; ${newerLabel} mean: ${formatMean(comparison.newer)}. Each column uses its own zero-centered scale.`}
    >
      {bars.map((bar) => {
        const width = scale === 0 ? 0 : (Math.abs(bar.value) / scale) * 50;
        const left = bar.value < 0 ? 50 - width : 50;
        return (
          <div className="comparison-bar-row" key={bar.kind}>
            <span className="comparison-bar-label">
              {bar.kind === "older" ? "Older" : "Newer"}
            </span>
            <span className="comparison-bar-track">
              <span
                className={`comparison-bar ${bar.kind}`}
                style={{ left: `${left}%`, width: `${width}%` }}
              />
              <span className="comparison-zero-line" />
            </span>
          </div>
        );
      })}
      <div className="comparison-scale-labels">
        {scale === 0 ? (
          <span>Both means are zero</span>
        ) : (
          <>
            <span>{formatMean(-scale)}</span>
            <span>0</span>
            <span>{formatMean(scale)}</span>
          </>
        )}
      </div>
    </div>
  );
}

function NumericComparisonCard({
  comparison,
  olderLabel,
  newerLabel,
}: {
  comparison: NumericComparison;
  olderLabel: string;
  newerLabel: string;
}) {
  return (
    <article className="numeric-comparison-card">
      <div className="numeric-comparison-heading">
        <h4 className="numeric-comparison-title">{comparison.column}</h4>
        <span className="numeric-comparison-type">{comparison.dtype}</span>
      </div>
      <div className="comparison-values">
        <div className="comparison-value older">
          <span className="comparison-dataset-label">
            <span className="comparison-legend-swatch older" aria-hidden="true" />
            {olderLabel} mean
          </span>
          <strong
            title={`Mean for ${olderLabel}: ${formatMean(comparison.older)}`}
          >
            {formatMean(comparison.older)}
          </strong>
        </div>
        <div className="comparison-value newer">
          <span className="comparison-dataset-label">
            <span className="comparison-legend-swatch newer" aria-hidden="true" />
            {newerLabel} mean
          </span>
          <strong
            title={`Mean for ${newerLabel}: ${formatMean(comparison.newer)}`}
          >
            {formatMean(comparison.newer)}
          </strong>
        </div>
      </div>
      <ComparisonBars
        comparison={comparison}
        olderLabel={olderLabel}
        newerLabel={newerLabel}
      />
    </article>
  );
}

export function DatasetComparison({ report }: DatasetComparisonProps) {
  const comparison = report.datasets.comparison;
  const olderProfile = report.datasets.old;
  const newerProfile = report.datasets.new;
  const chartData = numericComparisons(
    olderProfile?.columns,
    newerProfile?.columns,
  );
  const olderLabel = datasetLabel(report.metadata.old_dataset, "Older dataset");
  const newerLabel = datasetLabel(report.metadata.new_dataset, "Newer dataset");

  return (
    <section className="section-card comparison-panel">
      <div className="section-heading">
        <div>
          <h2 className="section-title">Dataset comparison</h2>
          <p className="section-description">
            Profile metrics and per-column numeric means from the uploaded versions.
          </p>
        </div>
      </div>

      {!comparison ? (
        <div className="chart-empty">
          Dataset comparison metrics are unavailable.
        </div>
      ) : (
        <>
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

          <section
            className="numeric-comparisons"
            aria-labelledby="numeric-comparisons-title"
          >
            <div className="numeric-comparisons-heading">
              <div>
                <h3 id="numeric-comparisons-title">Numeric mean comparisons</h3>
                <p>
                  Each column has its own zero-centered scale. Unit metadata is
                  not included in this report; values are shown as supplied for
                  each column.
                </p>
              </div>
              <div className="comparison-legend" aria-label="Dataset legend">
                <span>
                  <span
                    className="comparison-legend-swatch older"
                    aria-hidden="true"
                  />
                  {olderLabel}
                </span>
                <span>
                  <span
                    className="comparison-legend-swatch newer"
                    aria-hidden="true"
                  />
                  {newerLabel}
                </span>
              </div>
            </div>
            {chartData.length === 0 ? (
              <div className="chart-empty">
                No shared numeric columns have finite means in both dataset
                profiles.
              </div>
            ) : (
              <div className="numeric-comparison-grid">
                {chartData.map((item, index) => (
                  <NumericComparisonCard
                    comparison={item}
                    olderLabel={olderLabel}
                    newerLabel={newerLabel}
                    key={`${item.column}-${index}`}
                  />
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </section>
  );
}
