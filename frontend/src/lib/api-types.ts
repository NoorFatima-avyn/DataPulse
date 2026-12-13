export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export type Severity = "critical" | "warning" | "info";
export type FindingCategory = "schema" | "quality" | "drift" | "other";

export interface CodeReference {
  line: number;
  snippet: string;
}

export interface Finding {
  category: string;
  severity: Severity;
  column: string | null;
  title?: string | null;
  detail?: string | null;
  old_value?: JsonValue;
  new_value?: JsonValue;
  code_refs: CodeReference[];
  explanation?: string | null;
  recommended_action?: string | null;
}

export interface NumericStats {
  count: number;
  mean: number | null;
  median: number | null;
  std: number | null;
  min: number | null;
  q25: number | null;
  q50: number | null;
  q75: number | null;
  max: number | null;
}

export interface ValueCount {
  value: string;
  count: number;
}

export interface CategoricalStats {
  count: number;
  unique_count: number;
  most_frequent: string | null;
  most_frequent_count: number;
  top_values: ValueCount[];
}

export interface ColumnProfile {
  name: string;
  dtype: string;
  logical_type: "numeric" | "boolean" | "datetime" | "categorical";
  non_null_count: number;
  missing_count: number;
  missing_pct: number;
  unique_count: number;
  memory_bytes: number;
  numeric_stats: NumericStats | null;
  categorical_stats: CategoricalStats | null;
}

export interface DatasetProfile {
  row_count: number;
  column_count: number;
  duplicate_row_count: number;
  duplicate_row_pct: number;
  total_missing_count: number;
  total_missing_pct: number;
  memory_bytes: number;
  columns: ColumnProfile[];
}

export interface HealthScore {
  score?: number | null;
  status?: string | null;
  total_findings: number;
  raw_findings_count: number;
  duplicate_findings_ignored: number;
  critical_count: number;
  warning_count: number;
  info_count: number;
  deductions_by_severity?: Record<string, number> | null;
  deductions_by_category?: Record<string, number> | null;
  top_findings?: Finding[] | null;
  explanation?: string | null;
  scoring_rules?: ScoringRules | null;
  finding_contributions?: ScoreFindingContribution[] | null;
  score_overridden?: boolean;
}

export interface ScoringRules {
  starting_score: number;
  weights_by_severity: Record<string, number>;
  caps_by_severity: Record<string, number>;
  status_thresholds: {
    healthy_min: number;
    needs_attention_min: number;
    degraded_min: number;
  };
  formula: string;
}

export interface ScoreFindingContribution {
  category: string;
  severity: Severity;
  title: string;
  recommended_action: string | null;
}

export interface ReportMetadata {
  tool: string;
  version: string;
  report_format_version: string;
  generated_at: string;
  old_dataset: string;
  new_dataset: string;
  code_sources: string[];
}

export interface ReportSummary {
  health_score: number;
  overall_status: string;
  total_findings: number;
  critical_count: number;
  warning_count: number;
  info_count: number;
  affected_code_findings_count: number;
  total_code_references: number;
  headline: string;
  recommended_actions: string[];
}

export interface DatasetComparison {
  row_count_old: number;
  row_count_new: number;
  row_count_delta: number;
  column_count_old: number;
  column_count_new: number;
  column_count_delta: number;
  duplicate_rows_old: number;
  duplicate_rows_new: number;
  duplicate_rows_delta: number;
  missing_cells_old: number;
  missing_cells_new: number;
  missing_cells_delta: number;
  memory_bytes_old: number;
  memory_bytes_new: number;
}

export interface CodeImpact {
  analyzed: boolean;
  affected_columns: string[];
  total_references: number;
  impacts: Array<{
    column: string | null;
    category: string;
    severity: Severity;
    title: string;
    code_refs: CodeReference[];
  }>;
}

export interface AnalysisReport {
  metadata: ReportMetadata;
  summary: ReportSummary;
  health: HealthScore;
  datasets: {
    old: DatasetProfile | null;
    new: DatasetProfile | null;
    comparison: DatasetComparison | null;
  };
  findings: Record<FindingCategory, Finding[]>;
  code_impact: CodeImpact;
}

export interface AnalysisResponse {
  report: AnalysisReport;
  markdown_report: string;
}

export interface AnalysisFiles {
  oldCsv: File;
  newCsv: File;
  codeFile?: File;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isFinding(value: unknown): value is Finding {
  if (!isRecord(value)) return false;
  const refs = value.code_refs;
  return (
    typeof value.category === "string" &&
    (value.severity === "critical" ||
      value.severity === "warning" ||
      value.severity === "info") &&
    (typeof value.column === "string" || value.column === null) &&
    (value.title === undefined || typeof value.title === "string" || value.title === null) &&
    (value.detail === undefined || typeof value.detail === "string" || value.detail === null) &&
    Array.isArray(refs) &&
    refs.every(
      (reference) =>
        isRecord(reference) &&
        typeof reference.line === "number" &&
        typeof reference.snippet === "string",
    ) &&
    (value.explanation === undefined ||
      typeof value.explanation === "string" ||
      value.explanation === null) &&
    (value.recommended_action === undefined ||
      typeof value.recommended_action === "string" ||
      value.recommended_action === null)
  );
}

function isDatasetProfile(value: unknown): value is DatasetProfile | null {
  if (value === null) return true;
  if (!isRecord(value)) return false;
  return (
    typeof value.row_count === "number" &&
    typeof value.column_count === "number" &&
    typeof value.duplicate_row_count === "number" &&
    typeof value.total_missing_count === "number" &&
    Array.isArray(value.columns)
  );
}

export function isAnalysisResponse(value: unknown): value is AnalysisResponse {
  if (!isRecord(value) || !isRecord(value.report)) return false;
  const report = value.report;
  const summary = report.summary;
  const metadata = report.metadata;
  const health = report.health;
  const datasets = report.datasets;
  const findings = report.findings;
  const codeImpact = report.code_impact;

  if (
    typeof value.markdown_report !== "string" ||
    !isRecord(metadata) ||
    typeof metadata.old_dataset !== "string" ||
    typeof metadata.new_dataset !== "string" ||
    !isRecord(summary) ||
    typeof summary.health_score !== "number" ||
    typeof summary.total_findings !== "number" ||
    !isRecord(health) ||
    (health.score !== undefined &&
      health.score !== null &&
      typeof health.score !== "number") ||
    (health.status !== undefined &&
      health.status !== null &&
      typeof health.status !== "string") ||
    !isRecord(datasets) ||
    !isDatasetProfile(datasets.old) ||
    !isDatasetProfile(datasets.new) ||
    !isRecord(findings) ||
    !isRecord(codeImpact) ||
    !Array.isArray(codeImpact.impacts)
  ) {
    return false;
  }

  return (["schema", "quality", "drift", "other"] as const).every(
    (category) =>
      Array.isArray(findings[category]) && findings[category].every(isFinding),
  );
}
