import {
  Children,
  isValidElement,
  type ReactElement,
  type ReactNode,
} from "react";
import { describe, expect, it, vi } from "vitest";
import { ReportDownloads } from "@/components/report-downloads";
import type { AnalysisResponse } from "@/lib/api-types";

const response: AnalysisResponse = {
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
      recommended_actions: [],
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
    },
    datasets: { old: null, new: null, comparison: null },
    findings: {
      schema: [],
      quality: [
        {
          category: "quality",
          severity: "warning",
          column: "age",
          title: "Missing values increased",
          detail: "Missing values increased from 0 to 1.",
          code_refs: [],
        },
      ],
      drift: [],
      other: [],
    },
    code_impact: {
      analyzed: false,
      affected_columns: [],
      total_references: 0,
      impacts: [],
    },
  },
  markdown_report: "# Actual backend report\n\nHealth score: 95.",
};

function findButtonHandlers(
  node: ReactNode,
): Array<ReactElement<{ children?: ReactNode; onClick?: () => void }>> {
  if (
    !isValidElement<{
      children?: ReactNode;
      onClick?: () => void;
    }>(node)
  ) {
    return [];
  }
  const buttons =
    node.type === "button" && typeof node.props.onClick === "function"
      ? [node]
      : [];
  return [
    ...buttons,
    ...Children.toArray(node.props.children).flatMap(findButtonHandlers),
  ];
}

describe("ReportDownloads", () => {
  it("downloads the backend report with the expected filenames and content types", async () => {
    const blobValues: Blob[] = [];
    const createObjectURL = vi
      .spyOn(URL, "createObjectURL")
      .mockImplementation((value) => {
        if (!(value instanceof Blob)) throw new TypeError("Expected a Blob.");
        blobValues.push(value);
        return `blob:report-${blobValues.length}`;
      });
    const revokeObjectURL = vi
      .spyOn(URL, "revokeObjectURL")
      .mockImplementation(() => undefined);
    const link = {
      href: "",
      download: "",
      click: vi.fn(),
      remove: vi.fn(),
    };
    const appendChild = vi.fn();
    vi.stubGlobal("document", {
      createElement: vi.fn(() => link),
      body: { appendChild },
    });
    vi.stubGlobal("window", {
      setTimeout: (callback: () => void) => {
        callback();
        return 1;
      },
    });

    const buttons = findButtonHandlers(ReportDownloads({ response }));
    expect(buttons).toHaveLength(2);

    buttons[0].props.onClick?.();
    expect(link.download).toBe("datapulse-report.md");
    expect(link.click).toHaveBeenCalledTimes(1);
    expect(blobValues[0].type).toBe("text/markdown;charset=utf-8");
    expect(await blobValues[0].text()).toBe(response.markdown_report);

    link.click.mockClear();
    buttons[1].props.onClick?.();
    expect(link.download).toBe("datapulse-report.json");
    expect(link.click).toHaveBeenCalledTimes(1);
    expect(blobValues[1].type).toBe("application/json");
    expect(JSON.parse(await blobValues[1].text())).toEqual(response.report);
    expect(appendChild).toHaveBeenCalledTimes(2);
    expect(link.remove).toHaveBeenCalledTimes(2);
    expect(createObjectURL).toHaveBeenCalledTimes(2);
    expect(revokeObjectURL).toHaveBeenCalledTimes(2);
  });
});
