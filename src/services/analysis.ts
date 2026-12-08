import type {
  AnalyzeRequest,
  AnalyzeResponse,
} from "../types/analysis";
import { ApiError, authenticatedFetch, throwApiError } from "./api";
import { readServerSentEvents } from "./sse";

export async function streamAnalysis(
  request: AnalyzeRequest,
  accessToken: string,
  userId: string,
  onStatus: (status: string) => void,
  signal?: AbortSignal,
): Promise<AnalyzeResponse> {
  const response = await authenticatedFetch(
    "/api/analyze/stream",
    accessToken,
    userId,
    {
      method: "POST",
      headers: {
        Accept: "text/event-stream",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(request),
      signal,
    },
  );

  if (!response.ok) {
    await throwApiError(response);
  }

  if (!response.headers.get("content-type")?.includes("text/event-stream")) {
    throw new ApiError("The server did not return an event stream.", response.status);
  }

  let result: AnalyzeResponse | null = null;

  for await (const event of readServerSentEvents(response)) {
    if (event.event === "status" || event.event === "done") {
      const payload = parseJson(event.data);
      if (isRecord(payload) && typeof payload.status === "string") {
        onStatus(payload.status);
      }
      continue;
    }

    if (event.event === "result") {
      const payload = parseJson(event.data);
      if (!isAnalyzeResponse(payload)) {
        throw new ApiError("The analysis response did not match the API schema.", 502);
      }
      result = payload;
      continue;
    }

    if (event.event === "error") {
      const payload = parseJson(event.data);
      const message =
        isRecord(payload) && typeof payload.detail === "string"
          ? payload.detail
          : "The analysis stream reported an unknown error.";
      const code =
        isRecord(payload) && typeof payload.error === "string"
          ? payload.error
          : null;
      throw new ApiError(message, 502, code);
    }
  }

  if (!result) {
    throw new ApiError("The analysis stream ended without a result.", 502);
  }

  return result;
}

function parseJson(value: string): unknown {
  try {
    return JSON.parse(value) as unknown;
  } catch {
    throw new ApiError("The server returned invalid JSON in its event stream.", 502);
  }
}

export function isAnalyzeResponse(value: unknown): value is AnalyzeResponse {
  if (!isRecord(value)) {
    return false;
  }

  return (
    typeof value.original_text === "string" &&
    isPreset(value.preset) &&
    Array.isArray(value.confirmed) &&
    value.confirmed.every(isConfirmedRequirement) &&
    Array.isArray(value.unclear) &&
    value.unclear.every(isUnclearPhrase) &&
    Array.isArray(value.missing) &&
    value.missing.every((item) => typeof item === "string") &&
    isDraftBrief(value.draft_brief) &&
    Array.isArray(value.deliverables_checklist) &&
    value.deliverables_checklist.every(isChecklistItem) &&
    Array.isArray(value.client_questions) &&
    value.client_questions.every(isClientQuestion)
  );
}

function isConfirmedRequirement(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.detail === "string" &&
    typeof value.quote === "string" &&
    typeof value.quote_verified === "boolean" &&
    isOptionalNullableNumber(value.start_index) &&
    isOptionalNullableNumber(value.end_index)
  );
}

function isUnclearPhrase(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.phrase === "string" &&
    typeof value.quote === "string" &&
    typeof value.reason === "string" &&
    typeof value.quote_verified === "boolean" &&
    isOptionalNullableNumber(value.start_index) &&
    isOptionalNullableNumber(value.end_index)
  );
}

function isChecklistItem(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.item === "string" &&
    (value.status === "confirmed" || value.status === "to_be_confirmed") &&
    (typeof value.source_quote === "string" ||
      value.source_quote === null ||
      value.source_quote === undefined)
  );
}

function isDraftBrief(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.text === "string" &&
    typeof value.email_text === "string" &&
    typeof value.whatsapp_text === "string"
  );
}

function isClientQuestion(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.priority === "number" &&
    typeof value.topic === "string" &&
    typeof value.question === "string" &&
    typeof value.email_text === "string" &&
    typeof value.whatsapp_text === "string"
  );
}

function isPreset(value: unknown): boolean {
  return (
    value === "website" ||
    value === "mobile_app" ||
    value === "ui_ux_design" ||
    value === "general"
  );
}

function isOptionalNullableNumber(value: unknown): value is number | null | undefined {
  return value === undefined || value === null || typeof value === "number";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
