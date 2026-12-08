import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./api";
import { isAnalyzeResponse, streamAnalysis } from "./analysis";
import type { AnalyzeRequest, AnalyzeResponse } from "../types/analysis";

const request: AnalyzeRequest = {
  original_text: "Build a website with a contact page.",
  preset: "website",
};

const analysisResponse: AnalyzeResponse = {
  original_text: request.original_text,
  preset: "website",
  confirmed: [
    {
      detail: "Build a website with a contact page.",
      quote: "Build a website with a contact page.",
      quote_verified: true,
      start_index: 0,
      end_index: 42,
    },
  ],
  unclear: [],
  missing: ["Budget or budget range"],
  draft_brief: {
    text: "Confirmed requirements:\n- Build a website with a contact page.",
    email_text: "Subject: Project brief",
    whatsapp_text: "Here is the draft brief.",
  },
  deliverables_checklist: [
    {
      item: "Build a website with a contact page.",
      status: "confirmed",
      source_quote: "Build a website with a contact page.",
    },
  ],
  client_questions: [
    {
      priority: 1,
      topic: "Budget or budget range",
      question: "What budget should we plan around?",
      email_text: "Could you clarify the project budget?",
      whatsapp_text: "What budget should we plan around?",
    },
  ],
};

function streamResponse(events: string[], status = 200): Response {
  return new Response(events.join(""), {
    status,
    headers: { "Content-Type": "text/event-stream" },
  });
}

function responseEvent(
  event: string,
  payload: unknown,
): string {
  return `event: ${event}\ndata: ${JSON.stringify(payload)}\n\n`;
}

describe("analysis API service", () => {
  beforeEach(() => {
    vi.stubEnv("VITE_API_BASE_URL", "https://api.briefready.example/");
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("constructs the documented POST request and returns its validated result", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValue(
      streamResponse([
        responseEvent("status", { status: "started" }),
        responseEvent("result", analysisResponse),
        responseEvent("done", { status: "complete" }),
      ]),
    );
    const statuses: string[] = [];

    await expect(streamAnalysis(request, "test-user-jwt", "test-user", (status) => statuses.push(status))).resolves.toEqual(
      analysisResponse,
    );

    expect(fetchMock).toHaveBeenCalledOnce();
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("https://api.briefready.example/api/analyze/stream");
    expect(init).toMatchObject({
      method: "POST",
      body: JSON.stringify(request),
    });
    const headers = new Headers(init?.headers);
    expect(headers.get("Accept")).toBe("text/event-stream");
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(headers.get("Authorization")).toBe("Bearer test-user-jwt");
    expect(statuses).toEqual(["started", "complete"]);
  });

  it("fails clearly without a configured API base URL", async () => {
    vi.stubEnv("VITE_API_BASE_URL", "");

    await expect(streamAnalysis(request, "test-user-jwt", "test-user", vi.fn())).rejects.toThrow(
      "The API address is not configured.",
    );
    expect(fetch).not.toHaveBeenCalled();
  });

  it("validates the documented analysis response shape", () => {
    expect(isAnalyzeResponse(analysisResponse)).toBe(true);
    expect(
      isAnalyzeResponse({
        ...analysisResponse,
        confirmed: [{ detail: "Missing quote fields" }],
      }),
    ).toBe(false);
    expect(
      isAnalyzeResponse({ ...analysisResponse, preset: "unsupported" }),
    ).toBe(false);
  });

  it("surfaces structured HTTP validation errors", async () => {
    vi.mocked(fetch).mockResolvedValue(
      new Response(
        JSON.stringify({
          error: "validation_error",
          detail: "original_text must not be empty.",
        }),
        {
          status: 422,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    await expect(streamAnalysis(request, "test-user-jwt", "test-user", vi.fn())).rejects.toMatchObject({
      name: "ApiError",
      status: 422,
      code: "validation_error",
      message: "original_text must not be empty.",
    });
  });

  it("surfaces an SSE error event and its backend error code", async () => {
    vi.mocked(fetch).mockResolvedValue(
      streamResponse([
        responseEvent("status", { status: "started" }),
        responseEvent("error", {
          error: "provider_unavailable",
          detail: "The analysis provider is unavailable.",
        }),
      ]),
    );

    await expect(streamAnalysis(request, "test-user-jwt", "test-user", vi.fn())).rejects.toMatchObject({
      name: "ApiError",
      status: 502,
      code: "provider_unavailable",
      message: "The analysis provider is unavailable.",
    });
  });

  it("rejects malformed, missing, and non-SSE results", async () => {
    vi.mocked(fetch).mockResolvedValue(
      streamResponse([responseEvent("result", { original_text: "incomplete" })]),
    );
    await expect(streamAnalysis(request, "test-user-jwt", "test-user", vi.fn())).rejects.toThrow(
      "The analysis response did not match the API schema.",
    );

    vi.mocked(fetch).mockResolvedValue(
      streamResponse([responseEvent("status", { status: "started" })]),
    );
    await expect(streamAnalysis(request, "test-user-jwt", "test-user", vi.fn())).rejects.toThrow(
      "The analysis stream ended without a result.",
    );

    vi.mocked(fetch).mockResolvedValue(
      new Response("{}", {
        headers: { "Content-Type": "application/json" },
      }),
    );
    await expect(streamAnalysis(request, "test-user-jwt", "test-user", vi.fn())).rejects.toThrow(
      "The server did not return an event stream.",
    );
  });

  it("rejects invalid JSON in a result event", async () => {
    vi.mocked(fetch).mockResolvedValue(
      streamResponse(["event: result\ndata: {not-json}\n\n"]),
    );

    const result = streamAnalysis(request, "test-user-jwt", "test-user", vi.fn());
    await expect(result).rejects.toBeInstanceOf(ApiError);
    await expect(result).rejects.toThrow(
      "The server returned invalid JSON in its event stream.",
    );
  });
});
