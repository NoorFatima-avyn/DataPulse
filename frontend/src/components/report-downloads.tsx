"use client";

import type { AnalysisResponse } from "@/lib/api-types";

function downloadText(content: string, filename: string, contentType: string) {
  const url = URL.createObjectURL(new Blob([content], { type: contentType }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function ReportDownloads({ response }: { response: AnalysisResponse }) {
  function downloadJson() {
    downloadText(
      `${JSON.stringify(response.report, null, 2)}\n`,
      "datapulse-report.json",
      "application/json",
    );
  }

  function downloadMarkdown() {
    downloadText(
      response.markdown_report,
      "datapulse-report.md",
      "text/markdown;charset=utf-8",
    );
  }

  return (
    <section className="section-card downloads-panel">
      <div className="section-heading">
        <div>
          <h2 className="section-title">Export report</h2>
          <p className="section-description">
            Download the report returned by the backend.
          </p>
        </div>
      </div>
      <div className="download-actions">
        <button className="secondary-button" type="button" onClick={downloadMarkdown}>
          Download Markdown
        </button>
        <button className="secondary-button" type="button" onClick={downloadJson}>
          Download JSON
        </button>
      </div>
      <p className="report-meta">
        Report generated {response.report.metadata.generated_at}
      </p>
    </section>
  );
}
