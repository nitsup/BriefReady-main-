import { ApiError, authenticatedFetch, throwApiError } from "./api";

export type PlanStatus = "provisional" | "ready_for_review";

export interface PlanElement {
  title: string;
  detail: string;
}

export interface PlanSection {
  title: string;
  content: string;
}

export interface PlanTask {
  title: string;
  description?: string | null;
  acceptance_criteria: string[];
  estimate?: string | null;
}

export interface PlanMilestone {
  title: string;
  description?: string | null;
  tasks: PlanTask[];
}

export interface ProjectPlan {
  id: string;
  project_id: string;
  conversation_id: string;
  revision: number;
  status: PlanStatus;
  format: string;
  title: string;
  objective: string;
  recommendation: string;
  rationale: string;
  elements: PlanElement[];
  sections: PlanSection[];
  milestones: PlanMilestone[];
  provider_metadata?: Record<string, unknown> | null;
  provider?: string | null;
  created_at: string;
}

export interface CreatePlanRequest {
  conversation_id: string;
  expected_conversation_version: number;
  client_request_id: string;
  allow_provisional: boolean;
  requested_format?: string;
}

export async function createProjectPlan(
  accessToken: string,
  userId: string,
  projectId: string,
  request: CreatePlanRequest,
): Promise<ProjectPlan> {
  const data = await requestJson(
    plansPath(projectId),
    accessToken,
    userId,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    },
  );
  if (!isProjectPlan(data)) {
    throw new ApiError("The generated plan did not match the API schema.", 502);
  }
  return data;
}

export async function listProjectPlans(
  accessToken: string,
  userId: string,
  projectId: string,
  signal?: AbortSignal,
): Promise<ProjectPlan[]> {
  const data = await requestJson(plansPath(projectId), accessToken, userId, {
    signal,
  });
  if (!Array.isArray(data) || !data.every(isProjectPlan)) {
    throw new ApiError("The plan history did not match the API schema.", 502);
  }
  return data;
}

export async function getProjectPlan(
  accessToken: string,
  userId: string,
  projectId: string,
  planId: string,
  signal?: AbortSignal,
): Promise<ProjectPlan> {
  const data = await requestJson(
    `${plansPath(projectId)}/${encodeURIComponent(planId)}`,
    accessToken,
    userId,
    { signal },
  );
  if (!isProjectPlan(data)) {
    throw new ApiError("The plan did not match the API schema.", 502);
  }
  return data;
}

async function requestJson(
  path: string,
  accessToken: string,
  userId: string,
  init: RequestInit,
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

function plansPath(projectId: string): string {
  return `/api/projects/${encodeURIComponent(projectId)}/plans`;
}

function isProjectPlan(value: unknown): value is ProjectPlan {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.project_id === "string" &&
    typeof value.conversation_id === "string" &&
    typeof value.revision === "number" &&
    Number.isInteger(value.revision) &&
    (value.status === "provisional" || value.status === "ready_for_review") &&
    typeof value.format === "string" &&
    typeof value.title === "string" &&
    typeof value.objective === "string" &&
    typeof value.recommendation === "string" &&
    typeof value.rationale === "string" &&
    Array.isArray(value.elements) &&
    value.elements.every(isPlanElement) &&
    Array.isArray(value.sections) &&
    value.sections.every(isPlanSection) &&
    Array.isArray(value.milestones) &&
    value.milestones.every(isPlanMilestone) &&
    (value.provider_metadata === undefined ||
      value.provider_metadata === null ||
      isRecord(value.provider_metadata)) &&
    (value.provider === undefined ||
      value.provider === null ||
      typeof value.provider === "string") &&
    typeof value.created_at === "string"
  );
}

function isPlanElement(value: unknown): value is PlanElement {
  return (
    isRecord(value) &&
    typeof value.title === "string" &&
    typeof value.detail === "string"
  );
}

function isPlanSection(value: unknown): value is PlanSection {
  return (
    isRecord(value) &&
    typeof value.title === "string" &&
    typeof value.content === "string"
  );
}

function isPlanMilestone(value: unknown): value is PlanMilestone {
  return (
    isRecord(value) &&
    typeof value.title === "string" &&
    (value.description === undefined ||
      value.description === null ||
      typeof value.description === "string") &&
    Array.isArray(value.tasks) &&
    value.tasks.every(isPlanTask)
  );
}

function isPlanTask(value: unknown): value is PlanTask {
  return (
    isRecord(value) &&
    typeof value.title === "string" &&
    (value.description === undefined ||
      value.description === null ||
      typeof value.description === "string") &&
    Array.isArray(value.acceptance_criteria) &&
    value.acceptance_criteria.every((criterion) => typeof criterion === "string") &&
    (value.estimate === undefined ||
      value.estimate === null ||
      typeof value.estimate === "string")
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
