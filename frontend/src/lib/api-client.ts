import {
  isAnalysisResponse,
  type AnalysisFiles,
  type AnalysisResponse,
} from "@/lib/api-types";

const ANALYZE_ENDPOINT = "/api/v1/analyze";

function getApiUrl(): string {
  if (process.env.NODE_ENV === "production") return ANALYZE_ENDPOINT;

  const configuredUrl = process.env.NEXT_PUBLIC_DATAPULSE_API_URL?.trim();
  return configuredUrl
    ? new URL(ANALYZE_ENDPOINT, configuredUrl).toString()
    : ANALYZE_ENDPOINT;
}

export async function analyzeDatasets(
  files: AnalysisFiles,
  signal?: AbortSignal,
): Promise<AnalysisResponse> {
  const formData = new FormData();
  formData.append("old_csv", files.oldCsv);
  formData.append("new_csv", files.newCsv);
  if (files.codeFile) formData.append("code_file", files.codeFile);

  const response = await fetch(getApiUrl(), {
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
