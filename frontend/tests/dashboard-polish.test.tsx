import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const stylesheet = readFileSync(
  new URL("../src/app/globals.css", import.meta.url),
  "utf8",
);
const layoutSource = readFileSync(
  new URL("../src/app/layout.tsx", import.meta.url),
  "utf8",
);

function rule(selector: string): string {
  const start = stylesheet.indexOf(`${selector} {`);
  if (start < 0) return "";
  const openingBrace = stylesheet.indexOf("{", start);
  let depth = 0;
  for (let index = openingBrace; index < stylesheet.length; index += 1) {
    if (stylesheet[index] === "{") depth += 1;
    if (stylesheet[index] === "}") depth -= 1;
    if (depth === 0) return stylesheet.slice(start, index + 1);
  }
  return "";
}

function mediaBlock(maxWidth: number): string {
  const start = stylesheet.indexOf(`@media (max-width: ${maxWidth}px)`);
  if (start < 0) return "";
  const openingBrace = stylesheet.indexOf("{", start);
  let depth = 0;
  for (let index = openingBrace; index < stylesheet.length; index += 1) {
    if (stylesheet[index] === "{") depth += 1;
    if (stylesheet[index] === "}") depth -= 1;
    if (depth === 0) return stylesheet.slice(start, index + 1);
  }
  return "";
}

function themeVariables(theme: "dark" | "light"): Record<string, string> {
  const start =
    theme === "dark"
      ? stylesheet.indexOf(":root,")
      : stylesheet.indexOf('html[data-theme="light"]');
  const end =
    theme === "dark"
      ? stylesheet.indexOf('html[data-theme="light"]')
      : stylesheet.indexOf("* {", start);
  const block = stylesheet.slice(start, end);
  return Object.fromEntries(
    [...block.matchAll(/--([\w-]+):\s*(#[\da-fA-F]{6})\s*;/g)].map(
      ([, name, value]) => [name, value.toLowerCase()],
    ),
  );
}

function luminance(hex: string): number {
  const channels = [1, 3, 5].map((index) =>
    Number.parseInt(hex.slice(index, index + 2), 16) / 255,
  );
  const linear = channels.map((channel) =>
    channel <= 0.04045
      ? channel / 12.92
      : ((channel + 0.055) / 1.055) ** 2.4,
  );
  return linear[0] * 0.2126 + linear[1] * 0.7152 + linear[2] * 0.0722;
}

function contrastRatio(first: string, second: string): number {
  const [lighter, darker] = [luminance(first), luminance(second)].sort(
    (left, right) => right - left,
  );
  return (lighter + 0.05) / (darker + 0.05);
}

describe("dashboard polish", () => {
  it("uses readable light-theme secondary and foreground text colors", () => {
    const light = themeVariables("light");
    const surfaces = [light.page, light.card, light["surface-raised"]];

    for (const surface of surfaces) {
      expect(contrastRatio(light.secondary, surface)).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(light.text, surface)).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(light.accent, surface)).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(light.critical, surface)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("preserves the dark palette and loads saved theme before interactive rendering", () => {
    const dark = themeVariables("dark");

    expect(dark.secondary).toBe("#8fa3c7");
    expect(layoutSource).toContain("<head>");
    expect(layoutSource).toContain("<script dangerouslySetInnerHTML=");
    expect(layoutSource).toContain('localStorage.getItem("datapulse-theme")');
    expect(layoutSource).toContain("suppressHydrationWarning");
  });

  it("uses three upload columns on desktop, two on tablet, and one on mobile", () => {
    expect(rule(".upload-grid")).toContain(
      "grid-template-columns: repeat(3, minmax(0, 1fr))",
    );
    expect(mediaBlock(900)).toContain(
      "grid-template-columns: repeat(2, minmax(0, 1fr))",
    );
    expect(mediaBlock(900)).toContain("grid-column: 1 / -1");
    expect(mediaBlock(640)).toContain("grid-template-columns: 1fr");
    expect(mediaBlock(640)).toContain("grid-column: auto");
  });

  it("stacks upload heading on mobile and prevents metric value overflow", () => {
    const mobile = mediaBlock(640);
    const narrowMobile = mediaBlock(480);

    expect(mobile).toContain("flex-direction: column");
    expect(rule(".metric-tile")).toContain("min-width: 0");
    expect(rule(".metric-value-row")).toContain("min-width: 0");
    expect(mobile).toContain("flex-wrap: wrap");
    expect(mobile).toContain("white-space: normal");
    expect(mobile).toContain("overflow-wrap: anywhere");
    expect(narrowMobile).toContain("grid-template-columns: minmax(0, 1fr)");
  });
});
