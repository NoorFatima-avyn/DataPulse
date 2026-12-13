"use client";

import { useState } from "react";
import { CodeImpactSection } from "@/components/code-impact-section";
import { DashboardHeader } from "@/components/dashboard-header";
import { DatasetComparison } from "@/components/dataset-comparison";
import { FindingsExplorer } from "@/components/findings-explorer";
import { HealthScoreCard } from "@/components/health-score-card";
import { ReportDownloads } from "@/components/report-downloads";
import { SeveritySummary } from "@/components/severity-summary";
import { UploadPanel } from "@/components/upload-panel";
import { analyzeDatasets } from "@/lib/api-client";
import type { AnalysisFiles, AnalysisResponse } from "@/lib/api-types";

export function Dashboard() {
  const [response, setResponse] = useState<AnalysisResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function runAnalysis(files: AnalysisFiles) {
    setIsLoading(true);
    setError(null);
    setResponse(null);
    try {
      setResponse(await analyzeDatasets(files));
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "The analysis request failed. Please try again.",
      );
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <div className="dashboard-shell">
      <DashboardHeader />

      <main>
        <section className="hero">
          <div>
            <p className="eyebrow">Dataset health monitor</p>
            <h1 className="hero-title">See what changed. Know what breaks.</h1>
            <p className="hero-copy">
              Compare two dataset versions, review health and drift findings,
              and trace changes to the code that consumes them.
            </p>
          </div>
        </section>

        <UploadPanel onAnalyze={runAnalysis} isLoading={isLoading} />

        {error && (
          <p className="error-banner" role="alert">
            {error}
          </p>
        )}

        {isLoading && (
          <div className="loading-banner" role="status" aria-live="polite">
            <span className="spinner" aria-hidden="true" />
            Analyzing dataset versions. This may take a little while.
          </div>
        )}

        {!response && !isLoading && !error && (
          <div className="empty-state">
            <strong>Your analysis will appear here</strong>
            <span>
              Select an older and newer CSV file to see the backend health score,
              findings, dataset comparison, and downloadable reports.
            </span>
          </div>
        )}

        {response && (
          <AnalysisResults response={response} />
        )}
      </main>

      <footer className="site-footer">
        <span>DataPulse · Dataset health &amp; change-impact monitor</span>
        <span>Results are based on the uploaded datasets and backend analysis.</span>
      </footer>
    </div>
  );
}

function AnalysisResults({ response }: { response: AnalysisResponse }) {
  const { report } = response;

  return (
    <section className="results-section" aria-label="Analysis results">
      <div className="results-top-grid">
        <HealthScoreCard health={report.health} />
        <SeveritySummary summary={report.summary} />
      </div>

      <DatasetComparison report={report} />

      <div className="findings-layout">
        <FindingsExplorer report={report} />
        <aside className="side-panels">
          <CodeImpactSection
            impact={report.code_impact}
            metadata={report.metadata}
          />
          <ReportDownloads response={response} />
        </aside>
      </div>
    </section>
  );
}
