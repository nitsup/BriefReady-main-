import type { AnalyzeResponse, AnalyzeRequest } from "../types/analysis";
import { ApiError, authenticatedFetch, throwApiError } from "./api";
import { isAnalyzeResponse } from "./analysis";
import { isProjectType, type ProjectType } from "../types/project";

export type ProjectStatus = "draft" | "active" | "completed" | "archived";

export interface Project {
  id: string;
  owner_id: string;
  title: string;
  description: string;
  project_type: ProjectType | null;
  custom_project_type: string | null;
  status: ProjectStatus;
  created_at: string;
  updated_at: string;
}

export interface ProjectCreate {
  title: string;
  description?: string;
  project_type?: ProjectType | null;
  custom_project_type?: string | null;
  status?: ProjectStatus;
}

export type ProjectUpdate = Partial<ProjectCreate>;

export interface AnalysisRun {
  id: string;
  project_id: string;
  original_text: string;
  preset: AnalyzeRequest["preset"];
  result: AnalyzeResponse;
  created_at: string;
}

export async function listProjects(
  accessToken: string,
  userId: string,
): Promise<Project[]> {
  const data = await requestJson("/api/projects", accessToken, userId, {
    method: "GET",
  });
  if (!Array.isArray(data) || !data.every(isProject)) {
    throw new ApiError("The project list did not match the API schema.", 502);
  }
  return data;
}

export async function createProject(
  accessToken: string,
  userId: string,
  project: ProjectCreate,
): Promise<Project> {
  const data = await requestJson("/api/projects", accessToken, userId, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(project),
  });
  if (!isProject(data)) {
    throw new ApiError("The created project did not match the API schema.", 502);
  }
  return data;
}

export async function getProject(
  accessToken: string,
  userId: string,
  projectId: string,
): Promise<Project> {
  const data = await requestJson(projectPath(projectId), accessToken, userId);
  if (!isProject(data)) {
    throw new ApiError("The project response did not match the API schema.", 502);
  }
  return data;
}

export async function updateProject(
  accessToken: string,
  userId: string,
  projectId: string,
  project: ProjectUpdate,
): Promise<Project> {
  const data = await requestJson(projectPath(projectId), accessToken, userId, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(project),
  });
  if (!isProject(data)) {
    throw new ApiError("The updated project did not match the API schema.", 502);
  }
  return data;
}

export async function deleteProject(
  accessToken: string,
  userId: string,
  projectId: string,
): Promise<void> {
  const response = await authenticatedFetch(
    projectPath(projectId),
    accessToken,
    userId,
    { method: "DELETE" },
  );
  if (!response.ok) {
    await throwApiError(response);
  }
}

export async function createAnalysisRun(
  accessToken: string,
  userId: string,
  projectId: string,
  request: AnalyzeRequest,
  signal?: AbortSignal,
): Promise<AnalysisRun> {
  const data = await requestJson(
    `${projectPath(projectId)}/analysis-runs`,
    accessToken,
    userId,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
      signal,
    },
  );
  if (!isAnalysisRun(data)) {
    throw new ApiError("The saved analysis did not match the API schema.", 502);
  }
  return data;
}

export async function listAnalysisRuns(
  accessToken: string,
  userId: string,
  projectId: string,
): Promise<AnalysisRun[]> {
  const data = await requestJson(
    `${projectPath(projectId)}/analysis-runs`,
    accessToken,
    userId,
  );
  if (!Array.isArray(data) || !data.every(isAnalysisRun)) {
    throw new ApiError("The analysis history did not match the API schema.", 502);
  }
  return data;
}

export async function getAnalysisRun(
  accessToken: string,
  userId: string,
  projectId: string,
  runId: string,
): Promise<AnalysisRun> {
  const data = await requestJson(
    `${projectPath(projectId)}/analysis-runs/${encodeURIComponent(runId)}`,
    accessToken,
    userId,
  );
  if (!isAnalysisRun(data)) {
    throw new ApiError("The analysis run did not match the API schema.", 502);
  }
  return data;
}

async function requestJson(
  path: string,
  accessToken: string,
  userId: string,
  init: RequestInit = {},
): Promise<unknown> {
  const response = await authenticatedFetch(path, accessToken, userId, init);
  if (!response.ok) {
    await throwApiError(response);
  }
  try {
    return await response.json();
  } catch {
    throw new ApiError("The server returned invalid JSON.", 502);
  }
}

function projectPath(projectId: string): string {
  return `/api/projects/${encodeURIComponent(projectId)}`;
}

function isProject(value: unknown): value is Project {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.owner_id === "string" &&
    typeof value.title === "string" &&
    typeof value.description === "string" &&
    (value.project_type === null || isProjectType(value.project_type)) &&
    (value.custom_project_type === null ||
      typeof value.custom_project_type === "string") &&
    (value.status === "draft" ||
      value.status === "active" ||
      value.status === "completed" ||
      value.status === "archived") &&
    typeof value.created_at === "string" &&
    typeof value.updated_at === "string"
  );
}

function isAnalysisRun(value: unknown): value is AnalysisRun {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.project_id === "string" &&
    typeof value.original_text === "string" &&
    (value.preset === "website" ||
      value.preset === "mobile_app" ||
      value.preset === "ui_ux_design" ||
      value.preset === "general") &&
    isAnalyzeResponse(value.result) &&
    typeof value.created_at === "string"
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
