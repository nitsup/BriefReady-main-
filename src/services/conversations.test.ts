import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  getConversation,
  listConversations,
  sendConversationMessage,
} from "./conversations";

const state = {
  version: 1,
  confirmed: [
    {
      detail: "Build a website.",
      confirmation: "user_stated",
      evidence: [
        {
          source: "conversation_message",
          message_id: "message-1",
          project_id: null,
          quote: "Build a website.",
        },
      ],
      suggestion_id: null,
    },
  ],
  unresolved_questions: ["Who is the audience?"],
  assumptions: [],
  conflicts: [],
  suggestions: [],
  understanding: null,
  facts: [],
  readiness: "needs_discovery",
  next_question_priority: "Who is the audience?",
};
const conversation = {
  id: "conversation-1",
  project_id: "project-1",
  title: "Discovery",
  status: "active",
  version: 1,
  state,
  created_at: "2026-12-08T10:00:00Z",
  updated_at: "2026-12-08T10:01:00Z",
};
const messages = [
  {
    id: "message-1",
    conversation_id: "conversation-1",
    position: 1,
    role: "user",
    content: "Build a website.",
    client_request_id: "request-1",
    state_version: 1,
    created_at: "2026-12-08T10:01:00Z",
  },
  {
    id: "message-2",
    conversation_id: "conversation-1",
    position: 2,
    role: "assistant",
    content: "Who is the audience?",
    client_request_id: "request-1",
    state_version: 1,
    created_at: "2026-12-08T10:01:01Z",
  },
];

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("persistent project conversations API", () => {
  beforeEach(() => {
    vi.stubEnv("VITE_API_BASE_URL", "https://api.briefready.example");
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("lists project conversations using the authenticated API", async () => {
    vi.mocked(fetch).mockResolvedValue(jsonResponse([{
      id: conversation.id,
      project_id: conversation.project_id,
      title: conversation.title,
      status: conversation.status,
      version: conversation.version,
      created_at: conversation.created_at,
      updated_at: conversation.updated_at,
    }]));

    await expect(
      listConversations("access-token", "user-1", "project-1"),
    ).resolves.toMatchObject([{ id: "conversation-1", version: 1 }]);
    const [url, init] = vi.mocked(fetch).mock.calls[0];
    expect(url).toBe(
      "https://api.briefready.example/api/projects/project-1/conversations",
    );
    expect(new Headers(init?.headers).get("Authorization")).toBe(
      "Bearer access-token",
    );
  });

  it("restores ordered messages and validates discovery-state versions", async () => {
    vi.mocked(fetch).mockResolvedValue(
      jsonResponse({ conversation, messages }),
    );

    await expect(
      getConversation(
        "access-token",
        "user-1",
        "project-1",
        "conversation-1",
      ),
    ).resolves.toMatchObject({
      conversation: { state: { confirmed: [{ confirmation: "user_stated" }] } },
      messages: [{ position: 1, role: "user" }, { position: 2, role: "assistant" }],
    });

    vi.mocked(fetch).mockResolvedValueOnce(
      jsonResponse({
        conversation: {
          ...conversation,
          state: { ...state, version: 0 },
        },
        messages,
      }),
    );
    await expect(
      getConversation(
        "access-token",
        "user-1",
        "project-1",
        "conversation-1",
      ),
    ).rejects.toThrow("The conversation did not match the API schema.");
  });

  it("does not automatically retry message mutations", async () => {
    vi.mocked(fetch).mockResolvedValue(
      jsonResponse(
        { error: "http_error", detail: "The AI provider is unavailable." },
        503,
      ),
    );

    await expect(
      sendConversationMessage(
        "access-token",
        "user-1",
        "project-1",
        "conversation-1",
        {
          action: "message",
          content: "Who are the users?",
          client_request_id: "idempotency-key",
          expected_version: 1,
        },
      ),
    ).rejects.toMatchObject({
      status: 503,
      message: "The AI provider is unavailable.",
    });
    expect(fetch).toHaveBeenCalledTimes(1);
    const [url, init] = vi.mocked(fetch).mock.calls[0];
    expect(url).toBe(
      "https://api.briefready.example/api/projects/project-1/conversations/conversation-1/messages",
    );
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({
      action: "message",
      content: "Who are the users?",
      client_request_id: "idempotency-key",
      expected_version: 1,
    });
  });

  it("sends skip_question as an explicit action with no project-fact content", async () => {
    vi.mocked(fetch).mockResolvedValue(
      jsonResponse({ error: "http_error", detail: "No assistant configured." }, 503),
    );
    await expect(
      sendConversationMessage(
        "access-token",
        "user-1",
        "project-1",
        "conversation-1",
        {
          action: "skip_question",
          content: "Skip this question",
          client_request_id: "skip-key",
          expected_version: 1,
        },
      ),
    ).rejects.toMatchObject({ status: 503 });
    expect(JSON.parse(String(vi.mocked(fetch).mock.calls[0][1]?.body))).toEqual({
      action: "skip_question",
      content: "Skip this question",
      client_request_id: "skip-key",
      expected_version: 1,
    });
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
