"use client";

import { useState, type FormEvent, type ChangeEvent } from "react";
import type { AnalysisFiles } from "@/lib/api-types";

interface UploadPanelProps {
  onAnalyze: (files: AnalysisFiles) => Promise<void>;
  isLoading: boolean;
}

function isCsv(file: File): boolean {
  return file.name.toLowerCase().endsWith(".csv");
}

function isSupportedCodeFile(file: File): boolean {
  const filename = file.name.toLowerCase();
  return filename.endsWith(".py") || filename.endsWith(".ipynb");
}

export function UploadPanel({ onAnalyze, isLoading }: UploadPanelProps) {
  const [oldCsv, setOldCsv] = useState<File | null>(null);
  const [newCsv, setNewCsv] = useState<File | null>(null);
  const [codeFile, setCodeFile] = useState<File | undefined>();
  const [validationError, setValidationError] = useState<string | null>(null);

  function chooseFile(
    event: ChangeEvent<HTMLInputElement>,
    fileType: "old" | "new" | "code",
  ) {
    const file = event.currentTarget.files?.[0];
    if (!file) {
      if (fileType === "old") setOldCsv(null);
      if (fileType === "new") setNewCsv(null);
      if (fileType === "code") setCodeFile(undefined);
      return;
    }

    if (fileType !== "code" && !isCsv(file)) {
      event.currentTarget.value = "";
      setValidationError("Choose a .csv file for each dataset version.");
      return;
    }
    if (fileType === "code" && !isSupportedCodeFile(file)) {
      event.currentTarget.value = "";
      setValidationError("The optional code file must be .py or .ipynb.");
      return;
    }

    setValidationError(null);
    if (fileType === "old") setOldCsv(file);
    if (fileType === "new") setNewCsv(file);
    if (fileType === "code") setCodeFile(file);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!oldCsv || !newCsv) {
      setValidationError("Select both the older and newer CSV files to continue.");
      return;
    }
    setValidationError(null);
    await onAnalyze({ oldCsv, newCsv, codeFile });
  }

  return (
    <form className="section-card upload-panel" onSubmit={submit}>
      <div className="section-heading">
        <div>
          <h2 className="section-title">Compare dataset versions</h2>
          <p className="section-description">
            Upload the earlier and latest CSV exports. Add the consumer script or
            notebook to trace code impact.
          </p>
        </div>
        <span className="tag">Files stay in this analysis request</span>
      </div>

      <div className="upload-grid">
        <div className="file-field">
          <label className="file-label" htmlFor="old-csv">
            Older dataset <span aria-hidden="true">*</span>
          </label>
          <input
            className="file-input"
            id="old-csv"
            name="old_csv"
            type="file"
            accept=".csv,text/csv"
            required
            onChange={(event) => chooseFile(event, "old")}
            disabled={isLoading}
          />
        </div>
        <div className="file-field">
          <label className="file-label" htmlFor="new-csv">
            Newer dataset <span aria-hidden="true">*</span>
          </label>
          <input
            className="file-input"
            id="new-csv"
            name="new_csv"
            type="file"
            accept=".csv,text/csv"
            required
            onChange={(event) => chooseFile(event, "new")}
            disabled={isLoading}
          />
        </div>
        <div className="file-field">
          <label className="file-label" htmlFor="code-file">
            Python or notebook <span className="tag">Optional</span>
          </label>
          <input
            className="file-input"
            id="code-file"
            name="code_file"
            type="file"
            accept=".py,.ipynb,text/x-python,application/json"
            onChange={(event) => chooseFile(event, "code")}
            disabled={isLoading}
          />
        </div>
      </div>

      <div className="upload-footer">
        <p className="upload-hint">
          Analysis is performed by the DataPulse backend. Uploaded code is
          inspected, not executed.
        </p>
        <button className="primary-button" type="submit" disabled={isLoading}>
          {isLoading ? (
            <>
              <span className="spinner" aria-hidden="true" />
              Analyzing…
            </>
          ) : (
            "Run analysis"
          )}
        </button>
      </div>
      {validationError && (
        <p className="error-banner" role="alert">
          {validationError}
        </p>
      )}
    </form>
  );
}
