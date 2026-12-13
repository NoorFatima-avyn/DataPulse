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

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function isNumberRecord(value: unknown): value is Record<string, number> {
  return (
    isRecord(value) &&
    Object.values(value).every(isFiniteNumber)
  );
}

function isJsonValue(value: unknown): value is JsonValue {
  if (
    value === null ||
    typeof value === "string" ||
    typeof value === "boolean"
  ) {
    return true;
  }
  if (isFiniteNumber(value)) return true;
  if (Array.isArray(value)) return value.every(isJsonValue);
  return isRecord(value) && Object.values(value).every(isJsonValue);
}

function isCodeReference(value: unknown): value is CodeReference {
  return (
    isRecord(value) &&
    isFiniteNumber(value.line) &&
    typeof value.snippet === "string"
  );
}

function isFinding(value: unknown): value is Finding {
  if (!isRecord(value)) return false;
  return (
    typeof value.category === "string" &&
    (value.severity === "critical" ||
      value.severity === "warning" ||
      value.severity === "info") &&
    (typeof value.column === "string" || value.column === null) &&
    (value.title === undefined || typeof value.title === "string" || value.title === null) &&
    (value.detail === undefined || typeof value.detail === "string" || value.detail === null) &&
    (value.old_value === undefined || isJsonValue(value.old_value)) &&
    (value.new_value === undefined || isJsonValue(value.new_value)) &&
    Array.isArray(value.code_refs) &&
    value.code_refs.every(isCodeReference) &&
    (value.explanation === undefined ||
      typeof value.explanation === "string" ||
      value.explanation === null) &&
    (value.recommended_action === undefined ||
      typeof value.recommended_action === "string" ||
      value.recommended_action === null)
  );
}

function isNumericStats(value: unknown): value is NumericStats {
  if (!isRecord(value)) return false;
  return (
    isFiniteNumber(value.count) &&
    ["mean", "median", "std", "min", "q25", "q50", "q75", "max"].every(
      (key) => value[key] === null || isFiniteNumber(value[key]),
    )
  );
}

function isCategoricalStats(value: unknown): value is CategoricalStats {
  return (
    isRecord(value) &&
    isFiniteNumber(value.count) &&
    isFiniteNumber(value.unique_count) &&
    (typeof value.most_frequent === "string" || value.most_frequent === null) &&
    isFiniteNumber(value.most_frequent_count) &&
    Array.isArray(value.top_values) &&
    value.top_values.every(
      (item) =>
        isRecord(item) &&
        typeof item.value === "string" &&
        isFiniteNumber(item.count),
    )
  );
}

function isColumnProfile(value: unknown): value is ColumnProfile {
  return (
    isRecord(value) &&
    typeof value.name === "string" &&
    typeof value.dtype === "string" &&
    (value.logical_type === "numeric" ||
      value.logical_type === "boolean" ||
      value.logical_type === "datetime" ||
      value.logical_type === "categorical") &&
    isFiniteNumber(value.non_null_count) &&
    isFiniteNumber(value.missing_count) &&
    isFiniteNumber(value.missing_pct) &&
    isFiniteNumber(value.unique_count) &&
    isFiniteNumber(value.memory_bytes) &&
    (value.numeric_stats === null || isNumericStats(value.numeric_stats)) &&
    (value.categorical_stats === null ||
      isCategoricalStats(value.categorical_stats))
  );
}

function isDatasetProfile(value: unknown): value is DatasetProfile | null {
  if (value === null) return true;
  return (
    isRecord(value) &&
    isFiniteNumber(value.row_count) &&
    isFiniteNumber(value.column_count) &&
    isFiniteNumber(value.duplicate_row_count) &&
    isFiniteNumber(value.duplicate_row_pct) &&
    isFiniteNumber(value.total_missing_count) &&
    isFiniteNumber(value.total_missing_pct) &&
    isFiniteNumber(value.memory_bytes) &&
    Array.isArray(value.columns) &&
    value.columns.every(isColumnProfile)
  );
}

function isDatasetComparison(value: unknown): value is DatasetComparison | null {
  if (value === null) return true;
  if (!isRecord(value)) return false;
  return [
    "row_count_old",
    "row_count_new",
    "row_count_delta",
    "column_count_old",
    "column_count_new",
    "column_count_delta",
    "duplicate_rows_old",
    "duplicate_rows_new",
    "duplicate_rows_delta",
    "missing_cells_old",
    "missing_cells_new",
    "missing_cells_delta",
    "memory_bytes_old",
    "memory_bytes_new",
  ].every((key) => isFiniteNumber(value[key]));
}

function isScoringRules(value: unknown): value is ScoringRules {
  if (!isRecord(value) || !isRecord(value.status_thresholds)) return false;
  const thresholds = value.status_thresholds;
  return (
    isFiniteNumber(value.starting_score) &&
    isNumberRecord(value.weights_by_severity) &&
    isNumberRecord(value.caps_by_severity) &&
    isFiniteNumber(thresholds.healthy_min) &&
    isFiniteNumber(thresholds.needs_attention_min) &&
    isFiniteNumber(thresholds.degraded_min) &&
    typeof value.formula === "string"
  );
}

function isFindingContribution(value: unknown): value is ScoreFindingContribution {
  return (
    isRecord(value) &&
    typeof value.category === "string" &&
    (value.severity === "critical" ||
      value.severity === "warning" ||
      value.severity === "info") &&
    typeof value.title === "string" &&
    (typeof value.recommended_action === "string" ||
      value.recommended_action === null)
  );
}

function isHealthScore(value: unknown): value is HealthScore {
  if (!isRecord(value)) return false;
  return (
    (value.score === undefined ||
      value.score === null ||
      isFiniteNumber(value.score)) &&
    (value.status === undefined ||
      value.status === null ||
      typeof value.status === "string") &&
    isFiniteNumber(value.total_findings) &&
    isFiniteNumber(value.raw_findings_count) &&
    isFiniteNumber(value.duplicate_findings_ignored) &&
    isFiniteNumber(value.critical_count) &&
    isFiniteNumber(value.warning_count) &&
    isFiniteNumber(value.info_count) &&
    (value.deductions_by_severity === undefined ||
      value.deductions_by_severity === null ||
      isNumberRecord(value.deductions_by_severity)) &&
    (value.deductions_by_category === undefined ||
      value.deductions_by_category === null ||
      isNumberRecord(value.deductions_by_category)) &&
    (value.top_findings === undefined ||
      value.top_findings === null ||
      (Array.isArray(value.top_findings) && value.top_findings.every(isFinding))) &&
    (value.explanation === undefined ||
      value.explanation === null ||
      typeof value.explanation === "string") &&
    (value.scoring_rules === undefined ||
      value.scoring_rules === null ||
      isScoringRules(value.scoring_rules)) &&
    (value.finding_contributions === undefined ||
      value.finding_contributions === null ||
      (Array.isArray(value.finding_contributions) &&
        value.finding_contributions.every(isFindingContribution))) &&
    (value.score_overridden === undefined ||
      typeof value.score_overridden === "boolean")
  );
}

function isReportMetadata(value: unknown): value is ReportMetadata {
  return (
    isRecord(value) &&
    typeof value.tool === "string" &&
    typeof value.version === "string" &&
    typeof value.report_format_version === "string" &&
    typeof value.generated_at === "string" &&
    typeof value.old_dataset === "string" &&
    typeof value.new_dataset === "string" &&
    isStringArray(value.code_sources)
  );
}

function isReportSummary(value: unknown): value is ReportSummary {
  return (
    isRecord(value) &&
    isFiniteNumber(value.health_score) &&
    typeof value.overall_status === "string" &&
    isFiniteNumber(value.total_findings) &&
    isFiniteNumber(value.critical_count) &&
    isFiniteNumber(value.warning_count) &&
    isFiniteNumber(value.info_count) &&
    isFiniteNumber(value.affected_code_findings_count) &&
    isFiniteNumber(value.total_code_references) &&
    typeof value.headline === "string" &&
    isStringArray(value.recommended_actions)
  );
}

function isCodeImpact(value: unknown): value is CodeImpact {
  return (
    isRecord(value) &&
    typeof value.analyzed === "boolean" &&
    isStringArray(value.affected_columns) &&
    isFiniteNumber(value.total_references) &&
    Array.isArray(value.impacts) &&
    value.impacts.every(
      (item) =>
        isRecord(item) &&
        (typeof item.column === "string" || item.column === null) &&
        typeof item.category === "string" &&
        (item.severity === "critical" ||
          item.severity === "warning" ||
          item.severity === "info") &&
        typeof item.title === "string" &&
        Array.isArray(item.code_refs) &&
        item.code_refs.every(isCodeReference),
    )
  );
}

export function isAnalysisResponse(value: unknown): value is AnalysisResponse {
  if (!isRecord(value) || !isRecord(value.report)) return false;
  const report = value.report;
  const findings = report.findings;
  if (
    typeof value.markdown_report !== "string" ||
    !isReportMetadata(report.metadata) ||
    !isReportSummary(report.summary) ||
    !isHealthScore(report.health) ||
    !isRecord(report.datasets) ||
    !isDatasetProfile(report.datasets.old) ||
    !isDatasetProfile(report.datasets.new) ||
    !isDatasetComparison(report.datasets.comparison) ||
    !isRecord(findings) ||
    !isCodeImpact(report.code_impact)
  ) {
    return false;
  }

  return (["schema", "quality", "drift", "other"] as const).every(
    (category) => {
      const entries = findings[category];
      return Array.isArray(entries) && entries.every(isFinding);
    },
  );
}
