import {
  isAnalysisResponse,
  type AnalysisFiles,
  type AnalysisResponse,
} from "@/lib/api-types";

function getApiUrl(): string {
  const configuredUrl = process.env.NEXT_PUBLIC_DATAPULSE_API_URL?.trim();
  if (!configuredUrl) {
    throw new Error(
      "The backend URL is not configured. Set NEXT_PUBLIC_DATAPULSE_API_URL and restart the frontend.",
    );
  }
  return configuredUrl.replace(/\/+$/, "");
}

export async function analyzeDatasets(
  files: AnalysisFiles,
  signal?: AbortSignal,
): Promise<AnalysisResponse> {
  const formData = new FormData();
  formData.append("old_csv", files.oldCsv);
  formData.append("new_csv", files.newCsv);
  if (files.codeFile) formData.append("code_file", files.codeFile);

  const response = await fetch(`${getApiUrl()}/api/v1/analyze`, {
    method: "POST",
    body: formData,
    cache: "no-store",
    signal,
  });

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new Error(
      response.ok
        ? "The backend returned a response that was not valid JSON."
        : `The analysis request failed with status ${response.status}.`,
    );
  }

  if (!response.ok) {
    const detail =
      typeof payload === "object" &&
      payload !== null &&
      "detail" in payload &&
      typeof payload.detail === "string"
        ? payload.detail
        : `The analysis request failed with status ${response.status}.`;
    throw new Error(detail);
  }

  if (!isAnalysisResponse(payload)) {
    throw new Error("The backend response did not match the DataPulse report format.");
  }

  return payload;
}
