import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createProjectPlan,
  getProjectPlan,
  listProjectPlans,
  type ProjectPlan,
} from "./plans";

const accessToken = "access-token";
const userId = "user-1";
const projectId = "project-1";
const plan: ProjectPlan = {
  id: "plan-1",
  project_id: projectId,
  conversation_id: "conversation-1",
  revision: 1,
  status: "provisional",
  format: "roadmap",
  title: "Artist portfolio roadmap",
  objective: "Help artists share work.",
  recommendation: "Start with a portfolio and contact flow.",
  rationale: "It addresses the stated discovery problem.",
  elements: [{ title: "Portfolio", detail: "Work samples and descriptions." }],
  sections: [{ title: "Audience", content: "Independent artists" }],
  milestones: [
    {
      title: "Foundation",
      tasks: [
        {
          title: "Define portfolio structure",
          acceptance_criteria: ["Sections are agreed with the owner."],
          estimate: "2 days",
        },
      ],
    },
  ],
  provider: "adaption",
  provider_metadata: { provider: "configured" },
  created_at: "2026-12-09T00:00:00Z",
};

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("project plans API", () => {
  beforeEach(() => {
    vi.stubEnv("VITE_API_BASE_URL", "https://api.briefready.example");
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("uses the plan routes and posts the coordinated request body once", async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(plan))
      .mockResolvedValueOnce(jsonResponse([plan]))
      .mockResolvedValueOnce(jsonResponse(plan));
    const request = {
      conversation_id: "conversation-1",
      expected_conversation_version: 3,
      client_request_id: "new-plan-request",
      allow_provisional: true,
      requested_format: "roadmap",
    };

    await expect(
      createProjectPlan(accessToken, userId, projectId, request),
    ).resolves.toEqual(plan);
    await expect(
      listProjectPlans(accessToken, userId, projectId),
    ).resolves.toEqual([plan]);
    await expect(
      getProjectPlan(accessToken, userId, projectId, plan.id),
    ).resolves.toEqual(plan);

    const calls = vi.mocked(fetch).mock.calls;
    expect(calls.map(([url]) => url)).toEqual([
      "https://api.briefready.example/api/projects/project-1/plans",
      "https://api.briefready.example/api/projects/project-1/plans",
      "https://api.briefready.example/api/projects/project-1/plans/plan-1",
    ]);
    expect(JSON.parse(String(calls[0][1]?.body))).toEqual(request);
    for (const [, init] of calls) {
      expect(new Headers(init?.headers).get("Authorization")).toBe(
        `Bearer ${accessToken}`,
      );
    }
    expect(fetch).toHaveBeenCalledTimes(3);
  });

  it("rejects plan data that does not match the typed response contract", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      jsonResponse({ ...plan, status: "draft" }),
    );
    await expect(
      getProjectPlan(accessToken, userId, projectId, plan.id),
    ).rejects.toThrow("The plan did not match the API schema.");
  });
});
