import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Dashboard } from "@/components/dashboard";
import { ThemeProvider } from "@/components/theme-provider";
import { analyzeDatasets } from "@/lib/api-client";
import {
  isAnalysisResponse,
  type AnalysisResponse,
} from "@/lib/api-types";

function validResponse(): AnalysisResponse {
  const finding = {
    category: "quality",
    severity: "warning" as const,
    column: "age",
    title: "Missing values increased",
    detail: "The missing-value count increased.",
    old_value: { count: 0 },
    new_value: { count: 1 },
    code_refs: [],
    explanation: "More age entries are blank.",
    recommended_action: "Check the upstream source.",
  };
  const profile = {
    row_count: 1,
    column_count: 1,
    duplicate_row_count: 0,
    duplicate_row_pct: 0,
    total_missing_count: 0,
    total_missing_pct: 0,
    memory_bytes: 8,
    columns: [
      {
        name: "age",
        dtype: "int64",
        logical_type: "numeric" as const,
        non_null_count: 1,
        missing_count: 0,
        missing_pct: 0,
        unique_count: 1,
        memory_bytes: 8,
        numeric_stats: {
          count: 1,
          mean: 20,
          median: 20,
          std: 0,
          min: 20,
          q25: 20,
          q50: 20,
          q75: 20,
          max: 20,
        },
        categorical_stats: null,
      },
    ],
  };
  return {
    report: {
      metadata: {
        tool: "DataPulse",
        version: "1",
        report_format_version: "1.0",
        generated_at: "2026-12-13T00:00:00Z",
        old_dataset: "older.csv",
        new_dataset: "newer.csv",
        code_sources: [],
      },
      summary: {
        health_score: 95,
        overall_status: "Healthy",
        total_findings: 1,
        critical_count: 0,
        warning_count: 1,
        info_count: 0,
        affected_code_findings_count: 0,
        total_code_references: 0,
        headline: "One warning.",
        recommended_actions: ["Check the upstream source."],
      },
      health: {
        score: 95,
        status: "Healthy",
        total_findings: 1,
        raw_findings_count: 1,
        duplicate_findings_ignored: 0,
        critical_count: 0,
        warning_count: 1,
        info_count: 0,
        deductions_by_severity: { critical: 0, warning: 5, info: 0 },
        deductions_by_category: { quality: 5 },
        top_findings: [finding],
        explanation: "One warning reduced the score.",
        scoring_rules: {
          starting_score: 100,
          weights_by_severity: { critical: 15, warning: 5, info: 1 },
          caps_by_severity: { critical: 100, warning: 35, info: 10 },
          status_thresholds: {
            healthy_min: 90,
            needs_attention_min: 70,
            degraded_min: 40,
          },
          formula: "starting score minus capped deductions",
        },
        finding_contributions: [
          {
            category: "quality",
            severity: "warning",
            title: "Missing values increased",
            recommended_action: "Check the upstream source.",
          },
        ],
        score_overridden: false,
      },
      datasets: {
        old: profile,
        new: profile,
        comparison: {
          row_count_old: 1,
          row_count_new: 1,
          row_count_delta: 0,
          column_count_old: 1,
          column_count_new: 1,
          column_count_delta: 0,
          duplicate_rows_old: 0,
          duplicate_rows_new: 0,
          duplicate_rows_delta: 0,
          missing_cells_old: 0,
          missing_cells_new: 1,
          missing_cells_delta: 1,
          memory_bytes_old: 8,
          memory_bytes_new: 8,
        },
      },
      findings: { schema: [], quality: [finding], drift: [], other: [] },
      code_impact: {
        analyzed: false,
        affected_columns: [],
        total_references: 0,
        impacts: [],
      },
    },
    markdown_report: "# DataPulse report",
  };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("analyzeDatasets", () => {
  it("uses the same-origin API path in production even if a local URL is set", async () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("NEXT_PUBLIC_DATAPULSE_API_URL", "http://localhost:8000");
    const responsePayload = validResponse();
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(
        new Response(JSON.stringify(responsePayload), { status: 200 }),
      );
    vi.stubGlobal("fetch", fetchMock);
    const files = {
      oldCsv: new File(["id\n1\n"], "older.csv", { type: "text/csv" }),
      newCsv: new File(["id\n2\n"], "newer.csv", { type: "text/csv" }),
    };

    await expect(analyzeDatasets(files)).resolves.toEqual(responsePayload);

    const [url, request] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/analyze");
    expect(request?.method).toBe("POST");
    expect(request?.cache).toBe("no-store");
    expect(request?.body).toBeInstanceOf(FormData);
    const formData = request?.body as FormData;
    expect((formData.get("old_csv") as File).name).toBe("older.csv");
    expect((formData.get("new_csv") as File).name).toBe("newer.csv");
    expect(formData.has("code_file")).toBe(false);
  });

  it("uses the explicitly configured local backend origin without duplicating API paths", async () => {
    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv("NEXT_PUBLIC_DATAPULSE_API_URL", "http://localhost:8000/api/");
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(
        new Response(JSON.stringify(validResponse()), { status: 200 }),
      );
    vi.stubGlobal("fetch", fetchMock);

    await analyzeDatasets({
      oldCsv: new File(["id\n1\n"], "older.csv"),
      newCsv: new File(["id\n2\n"], "newer.csv"),
    });

    expect(fetchMock.mock.calls[0][0]).toBe("http://localhost:8000/api/v1/analyze");
  });

  it("includes the optional code file under the backend multipart field name", async () => {
    vi.stubEnv("NEXT_PUBLIC_DATAPULSE_API_URL", "https://api.example.test");
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(
        new Response(JSON.stringify(validResponse()), { status: 200 }),
      );
    vi.stubGlobal("fetch", fetchMock);

    await analyzeDatasets({
      oldCsv: new File(["id\n1\n"], "older.csv"),
      newCsv: new File(["id\n2\n"], "newer.csv"),
      codeFile: new File(["df['age']"], "consumer.py"),
    });

    const formData = fetchMock.mock.calls[0][1]?.body as FormData;
    expect((formData.get("code_file") as File).name).toBe("consumer.py");
    expect(await (formData.get("code_file") as File).text()).toBe("df['age']");
  });

  it("reports backend-unavailable and failed HTTP responses", async () => {
    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv("NEXT_PUBLIC_DATAPULSE_API_URL", "https://api.example.test");
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new Error("offline")));
    const files = {
      oldCsv: new File(["id\n1\n"], "older.csv"),
      newCsv: new File(["id\n2\n"], "newer.csv"),
    };
    await expect(analyzeDatasets(files)).rejects.toThrow("offline");

    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Invalid CSV upload." }), {
          status: 422,
        }),
      ),
    );
    await expect(analyzeDatasets(files)).rejects.toThrow("Invalid CSV upload.");
  });

  it.each([
    [200, "The backend returned a response that was not valid JSON."],
    [502, "The analysis request failed with status 502."],
  ])("handles non-JSON backend responses with status %i", async (status, message) => {
    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv("NEXT_PUBLIC_DATAPULSE_API_URL", "https://api.example.test");
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>().mockResolvedValue(
        new Response("not JSON", { status }),
      ),
    );

    await expect(
      analyzeDatasets({
        oldCsv: new File(["id\n1\n"], "older.csv"),
        newCsv: new File(["id\n2\n"], "newer.csv"),
      }),
    ).rejects.toThrow(message);
  });

  it("rejects malformed or incomplete backend reports", async () => {
    const valid = validResponse();
    const metadata = Object.fromEntries(
      Object.entries(valid.report.metadata).filter(
        ([key]) => key !== "generated_at",
      ),
    );
    const missingMetadata: unknown = {
      ...valid,
      report: { ...valid.report, metadata },
    };
    const invalidRules: unknown = {
      ...valid,
      report: {
        ...valid.report,
        health: {
          ...valid.report.health,
          status: "Healthy",
          scoring_rules: {},
        },
      },
    };
    const invalidColumn: unknown = {
      ...valid,
      report: {
        ...valid.report,
        datasets: {
          ...valid.report.datasets,
          old: { ...valid.report.datasets.old, columns: [null] },
        },
      },
    };

    expect(isAnalysisResponse(valid)).toBe(true);
    expect(isAnalysisResponse(missingMetadata)).toBe(false);
    expect(isAnalysisResponse(invalidRules)).toBe(false);
    expect(isAnalysisResponse(invalidColumn)).toBe(false);

    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv("NEXT_PUBLIC_DATAPULSE_API_URL", "https://api.example.test");
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>().mockResolvedValue(
        new Response(JSON.stringify(missingMetadata), { status: 200 }),
      ),
    );
    await expect(
      analyzeDatasets({
        oldCsv: new File(["id\n1\n"], "older.csv"),
        newCsv: new File(["id\n2\n"], "newer.csv"),
      }),
    ).rejects.toThrow("did not match the DataPulse report format");
  });

  it("shows an empty state instead of fabricated analysis before an API response", () => {
    const markup = renderToStaticMarkup(
      createElement(ThemeProvider, null, createElement(Dashboard)),
    );

    expect(markup).toContain("Your analysis will appear here");
    expect(markup).not.toContain('aria-label="Analysis results"');
    expect(markup).not.toContain("score-card");
  });
});
