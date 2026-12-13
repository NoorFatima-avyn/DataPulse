import { createElement } from "react";
import { readFileSync } from "node:fs";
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

const stylesheet = readFileSync(
  new URL("../src/app/globals.css", import.meta.url),
  "utf8",
);

function cssRule(selector: string): string {
  const start = stylesheet.indexOf(`${selector} {`);
  if (start < 0) return "";
  const end = stylesheet.indexOf("}", start);
  return stylesheet.slice(start, end);
}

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
    expect(markup).toContain("No recommended action was provided by the analysis.");
    expect(markup).toContain("<details class=\"finding-technical\">");
    expect(markup).toContain("Technical details");
    expect(markup).toContain("PSI=0.651");
    expect(markup).toContain("—");
  });

  it("renders provided explanations and recommended actions separately from technical details", () => {
    const markup = renderToStaticMarkup(
      createElement(FindingCard, {
        finding: {
          ...findingWithoutExplanation,
          explanation: "The regional mix shifted toward the south.",
          recommended_action: "Confirm the regional change with the data owner.",
        },
      }),
    );

    expect(markup).toContain("The regional mix shifted toward the south.");
    expect(markup).toContain("Confirm the regional change with the data owner.");
    expect(markup).toContain("<details class=\"finding-technical\">");
    expect(markup).not.toContain("<details class=\"finding-technical\" open>");
  });

  it.each([
    ["critical", "Critical", "finding-card--critical", "severity-badge--critical", "!"],
    ["warning", "Warning", "finding-card--warning", "severity-badge--warning", "!"],
    ["info", "Informational", "finding-card--info", "severity-badge--info", "i"],
  ] as const)(
    "renders %s with its matching label, badge, and card severity class",
    (severity, label, cardClass, badgeClass, marker) => {
      const markup = renderToStaticMarkup(
        createElement(FindingCard, {
          finding: { ...findingWithoutExplanation, severity },
        }),
      );

      expect(markup).toContain(`class="finding-card ${cardClass}"`);
      expect(markup).toContain(`class="severity-badge ${badgeClass}"`);
      expect(markup).toContain(`>${label}</span>`);
      expect(markup).toContain(`aria-hidden="true">${marker}</span>`);
    },
  );

  it("renders long titles, explanations, actions, and technical details intact with wrapping styles", () => {
    const longText = "long_column_name_".repeat(12);
    const markup = renderToStaticMarkup(
      createElement(FindingCard, {
        finding: {
          ...findingWithoutExplanation,
          column: longText,
          title: longText,
          explanation: longText,
          recommended_action: longText,
          detail: longText,
        },
      }),
    );

    expect(markup).toContain(longText);
    expect(cssRule(".finding-title")).toContain("overflow-wrap: anywhere");
    expect(cssRule(".finding-meta")).toContain("flex-wrap: wrap");
    expect(cssRule(".tag")).toContain("overflow-wrap: anywhere");
    expect(stylesheet).toMatch(
      /\.finding-plain-language p,\s*\.finding-recommended-action p\s*\{[\s\S]*?overflow-wrap:\s*anywhere/,
    );
    expect(cssRule(".finding-copy")).toContain("overflow-wrap: anywhere");
  });

  it("uses existing severity tokens in both theme palettes", () => {
    const lightTheme = stylesheet.slice(
      stylesheet.indexOf('html[data-theme="light"]'),
      stylesheet.indexOf("* {"),
    );
    const darkTheme = stylesheet.slice(
      stylesheet.indexOf(":root,"),
      stylesheet.indexOf('html[data-theme="light"]'),
    );

    for (const token of ["--critical:", "--warning:", "--accent:"]) {
      expect(darkTheme).toContain(token);
      expect(lightTheme).toContain(token);
    }
    expect(cssRule(".finding-card--critical")).toContain("var(--critical)");
    expect(cssRule(".finding-card--warning")).toContain("var(--warning)");
    expect(cssRule(".finding-card--info")).toContain("var(--accent)");
  });
});
