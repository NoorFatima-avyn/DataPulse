import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { FindingCard } from "@/components/finding-card";
import type { Finding } from "@/lib/api-types";

const findingWithoutExplanation: Finding = {
  category: "drift",
  severity: "critical",
  column: "income",
  title: "Major numeric drift in 'income'",
  detail: "PSI=0.651; KS p=0.001.",
  old_value: null,
  new_value: undefined,
  code_refs: [],
};

describe("FindingCard", () => {
  it.each([
    ["missing", undefined, undefined],
    ["null", null, null],
  ])("renders fallback explanation and action when fields are %s", (_label, explanation, action) => {
    const markup = renderToStaticMarkup(
      createElement(FindingCard, {
        finding: {
          ...findingWithoutExplanation,
          explanation,
          recommended_action: action,
        },
      }),
    );

    expect(markup).toContain("What changed and why it matters");
    expect(markup).toContain("A data pattern changed and may affect results based on the earlier data.");
    expect(markup).toContain("Recommended action");
    expect(markup).toContain("Check whether the change is expected");
    expect(markup).toContain("<details class=\"finding-technical\">");
    expect(markup).toContain("Technical details");
    expect(markup).toContain("PSI=0.651");
    expect(markup).toContain("—");
  });
});
