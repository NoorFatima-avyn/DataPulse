import { describe, expect, it } from "vitest";
import { filterFindings } from "@/components/findings-explorer";
import type {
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
});
