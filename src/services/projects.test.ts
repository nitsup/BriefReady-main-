import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createAnalysisRun,
  createProject,
  deleteProject,
  getAnalysisRun,
  getProject,
  listAnalysisRuns,
  listProjects,
  updateProject,
} from "./projects";

const accessToken = "user-access-token";
const userId = "user-1";
const project = {
  id: "project-1",
  owner_id: "user-1",
  title: "Website",
  description: "A project site",
  project_type: "website_development",
  custom_project_type: null,
  status: "draft",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};
const result = {
  original_text: "Build a website",
  preset: "website",
  confirmed: [],
  unclear: [],
  missing: [],
  draft_brief: { text: "", email_text: "", whatsapp_text: "" },
  deliverables_checklist: [],
  client_questions: [],
};
const run = {
  id: "run-1",
  project_id: project.id,
  original_text: "Build a website",
  preset: "website",
  result,
  created_at: "2026-01-02T00:00:00Z",
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("persistent project API", () => {
  beforeEach(() => {
    vi.stubEnv("VITE_API_BASE_URL", "https://api.briefready.example");
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("lists projects with the current user's bearer token", async () => {
    vi.mocked(fetch).mockResolvedValue(jsonResponse([project]));

    await expect(listProjects(accessToken, userId)).resolves.toEqual([project]);
    const [url, init] = vi.mocked(fetch).mock.calls[0];
    expect(url).toBe("https://api.briefready.example/api/projects");
    expect(new Headers(init?.headers).get("Authorization")).toBe(
      `Bearer ${accessToken}`,
    );
  });

  it("creates and updates projects without accepting or sending an owner id", async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(project, 201))
      .mockResolvedValueOnce(
        jsonResponse({ ...project, title: "Updated website" }),
      );

    await createProject(accessToken, userId, {
      title: "Website",
      description: "A project site",
      project_type: "other",
      custom_project_type: "Community garden",
    });
    await updateProject(accessToken, userId, project.id, {
      title: "Updated website",
      project_type: "other",
      custom_project_type: "Neighborhood garden",
    });

    const createInit = vi.mocked(fetch).mock.calls[0][1];
    expect(JSON.parse(String(createInit?.body))).toEqual({
      title: "Website",
      description: "A project site",
      project_type: "other",
      custom_project_type: "Community garden",
    });
    const updateInit = vi.mocked(fetch).mock.calls[1][1];
    expect(updateInit?.method).toBe("PATCH");
    expect(JSON.parse(String(updateInit?.body))).toEqual({
      title: "Updated website",
      project_type: "other",
      custom_project_type: "Neighborhood garden",
    });
    for (const [, init] of vi.mocked(fetch).mock.calls) {
      expect(new Headers(init?.headers).get("Authorization")).toBe(
        `Bearer ${accessToken}`,
      );
    }
  });

  it("retrieves a project and deletes it with authenticated requests", async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(project))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    await expect(getProject(accessToken, userId, project.id)).resolves.toEqual(project);
    await expect(deleteProject(accessToken, userId, project.id)).resolves.toBeUndefined();
    expect(vi.mocked(fetch).mock.calls[0][0]).toBe(
      "https://api.briefready.example/api/projects/project-1",
    );
    expect(vi.mocked(fetch).mock.calls[1][1]?.method).toBe("DELETE");
  });

  it("creates, lists, and retrieves analysis runs from their project route", async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(run, 201))
      .mockResolvedValueOnce(jsonResponse([run]))
      .mockResolvedValueOnce(jsonResponse(run));
    const request = { original_text: "Build a website", preset: "website" as const };

    await expect(
      createAnalysisRun(accessToken, userId, project.id, request),
    ).resolves.toEqual(run);
    await expect(listAnalysisRuns(accessToken, userId, project.id)).resolves.toEqual([run]);
    await expect(
      getAnalysisRun(accessToken, userId, project.id, run.id),
    ).resolves.toEqual(run);

    const calls = vi.mocked(fetch).mock.calls;
    expect(calls.map(([url]) => url)).toEqual([
      "https://api.briefready.example/api/projects/project-1/analysis-runs",
      "https://api.briefready.example/api/projects/project-1/analysis-runs",
      "https://api.briefready.example/api/projects/project-1/analysis-runs/run-1",
    ]);
    expect(JSON.parse(String(calls[0][1]?.body))).toEqual(request);
    for (const [, init] of calls) {
      expect(new Headers(init?.headers).get("Authorization")).toBe(
        `Bearer ${accessToken}`,
      );
    }
  });

  it("rejects malformed project data and preserves backend errors", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(jsonResponse([{ ...project, id: 8 }]));
    await expect(listProjects(accessToken, userId)).rejects.toThrow(
      "The project list did not match the API schema.",
    );

    vi.mocked(fetch).mockResolvedValueOnce(
      jsonResponse(
        { error: "http_error", detail: "Project not found." },
        404,
      ),
    );
    await expect(getProject(accessToken, userId, project.id)).rejects.toMatchObject({
      status: 404,
      message: "Project not found.",
    });
  });
});
