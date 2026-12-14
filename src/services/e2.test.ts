import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createE2Project,
  listE2Projects,
  submitE2Message,
} from "./e2";

const project = {
  id: "project-1",
  owner_id: "user-1",
  title: "Website",
  description: "A project site",
  status: "draft",
  project_type: "website_development",
  custom_project_type: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

describe("E2 API service", () => {
  beforeEach(() => {
    vi.stubEnv("VITE_API_BASE_URL", "https://api.briefready.example");
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    vi.clearAllMocks();
  });

  it("reads paginated E2 projects through the authenticated v2 route", async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(
        Response.json({ items: [project], next_offset: 100, limit: 100 }),
      )
      .mockResolvedValueOnce(
        Response.json({ items: [], next_offset: null, limit: 100 }),
      );

    await expect(listE2Projects("user-jwt", "user-1")).resolves.toEqual([
      project,
    ]);

    expect(vi.mocked(fetch)).toHaveBeenCalledTimes(2);
    expect(String(vi.mocked(fetch).mock.calls[0][0])).toBe(
      "https://api.briefready.example/api/v2/projects?limit=100&offset=0",
    );
    expect(String(vi.mocked(fetch).mock.calls[1][0])).toBe(
      "https://api.briefready.example/api/v2/projects?limit=100&offset=100",
    );
    expect(
      new Headers(vi.mocked(fetch).mock.calls[0][1]?.headers).get(
        "Authorization",
      ),
    ).toBe("Bearer user-jwt");
  });

  it("includes the request ID required for idempotent project creation", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(Response.json(project, { status: 201 }));

    await createE2Project(
      "user-jwt",
      "user-1",
      { title: "Website", description: "A project site", status: "draft" },
      "request-1",
    );

    const request = vi.mocked(fetch).mock.calls[0][1];
    expect(String(vi.mocked(fetch).mock.calls[0][0])).toBe(
      "https://api.briefready.example/api/v2/projects",
    );
    expect(JSON.parse(String(request?.body))).toEqual({
      title: "Website",
      description: "A project site",
      status: "draft",
      client_request_id: "request-1",
    });
  });

  it("sends the message contract with state version and idempotency key", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      Response.json({
        user_message: {
          id: "message-1",
          project_id: "project-1",
          conversation_id: "conversation-1",
          task_id: "task-1",
          position: 1,
          role: "user",
          content: "Add a contact page.",
          client_request_id: "request-2",
          created_at: "2026-01-01T00:00:00Z",
        },
        task: {
          id: "task-1",
          project_id: "project-1",
          conversation_id: "conversation-1",
          task_type: "answer_discovery",
          status: "queued",
          error_code: null,
          error_detail: null,
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
          completed_at: null,
        },
        duplicate: false,
      }),
    );

    const result = await submitE2Message(
      "user-jwt",
      "user-1",
      "project-1",
      "conversation-1",
      "Add a contact page.",
      "request-2",
      3,
    );

    expect(result.task.status).toBe("queued");
    expect(JSON.parse(String(vi.mocked(fetch).mock.calls[0][1]?.body))).toEqual({
      content: "Add a contact page.",
      client_request_id: "request-2",
      expected_state_version: 3,
      action: "message",
    });
  });
});
