import { ApiError, authenticatedFetch, throwApiError } from "./api";
import type { Project, ProjectCreate } from "./projects";

export type ProjectType =
  | "software_development"
  | "website_development"
  | "mobile_applications"
  | "ai_ml"
  | "data_science"
  | "game_development"
  | "automation_robotics"
  | "hardware_engineering"
  | "scientific_research"
  | "academic_study"
  | "business_startup"
  | "marketing"
  | "content_creation"
  | "graphic_design"
  | "ui_ux_design"
  | "product_development"
  | "event_planning"
  | "career_development"
  | "personal_goals"
  | "education_teaching"
  | "finance_budget_planning"
  | "community_projects"
  | "writing_publishing"
  | "other";

export interface E2Project extends Project {
  project_type: ProjectType;
  custom_project_type: string | null;
}

export interface ProjectState {
  project_id: string;
  version: number;
  schema_version: 1;
  facts: ProjectFact[];
  questions: ProjectQuestion[];
  conflicts: ProjectConflict[];
  recommendations: ProjectRecommendation[];
  decisions: ProjectDecision[];
}

export interface ProjectFact {
  id: string;
  category: string;
  field_key: string;
  detail: string;
  epistemic_class: string;
  status: string;
}

export interface ProjectQuestion {
  id: string;
  question: string;
  why_it_matters: string;
  priority: number;
  status: string;
}

export interface ProjectConflict {
  id: string;
  description: string;
  status: string;
  resolution: string | null;
}

export interface ProjectRecommendation {
  id: string;
  title: string;
  recommendation: string;
  rationale: string;
  status: string;
}

export interface ProjectDecision {
  id: string;
  choice: string;
  rationale: string | null;
  approved_at: string;
  state_version: number;
}

export interface E2Conversation {
  id: string;
  project_id: string;
  created_by: string;
  title: string;
  status: "active" | "archived";
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface E2Message {
  id: string;
  project_id: string;
  conversation_id: string;
  task_id: string | null;
  position: number;
  role: "user" | "assistant";
  content: string;
  client_request_id: string;
  created_at: string;
}

export type E2TaskStatus =
  | "queued"
  | "running"
  | "waiting_approval"
  | "cancel_requested"
  | "completed"
  | "failed"
  | "cancelled";

export interface E2Task {
  id: string;
  project_id: string;
  conversation_id: string | null;
  task_type: string;
  status: E2TaskStatus;
  error_code: string | null;
  error_detail: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface E2TaskEvent {
  event_id: number;
  event_type: string;
  occurred_at: string;
  attempt: number;
  stage: string;
  payload: Record<string, unknown>;
}

export interface E2Proposal {
  proposal: {
    proposal_id: string;
    base_state_version: number;
    author_type: "model" | "user" | "system";
    proposal_digest: string;
    operations: Array<Record<string, unknown>>;
  };
  status: "pending" | "approved" | "rejected" | "superseded";
}

export interface E2MessageSubmission {
  user_message: E2Message;
  task: E2Task;
  duplicate: boolean;
}

export interface E2ProposalDecision {
  decision: {
    proposal_id: string;
    decision: "approve" | "reject";
    expected_state_version: number;
    proposal_digest: string;
    rationale: string | null;
  };
  state: ProjectState;
}

export async function listE2Projects(
  accessToken: string,
  userId: string,
): Promise<E2Project[]> {
  const projects: E2Project[] = [];
  let offset = 0;

  while (true) {
    const data = await requestJson(
      `/api/v2/projects?limit=100&offset=${offset}`,
      accessToken,
      userId,
    );
    if (
      !isRecord(data) ||
      !Array.isArray(data.items) ||
      !data.items.every(isE2Project) ||
      (data.next_offset !== null && !isNonNegativeInteger(data.next_offset))
    ) {
      throw schemaError("The E2 project list did not match the API schema.");
    }

    projects.push(...data.items);
    if (data.next_offset === null) {
      return projects;
    }
    if (data.next_offset <= offset) {
      throw schemaError("The E2 project list returned an invalid page cursor.");
    }
    offset = data.next_offset;
  }
}

export async function createE2Project(
  accessToken: string,
  userId: string,
  project: ProjectCreate,
  clientRequestId: string,
): Promise<E2Project> {
  const data = await requestJson("/api/v2/projects", accessToken, userId, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...project, client_request_id: clientRequestId }),
  });
  if (!isE2Project(data)) {
    throw schemaError("The created E2 project did not match the API schema.");
  }
  return data;
}

export async function getE2Project(
  accessToken: string,
  userId: string,
  projectId: string,
): Promise<E2Project> {
  const data = await requestJson(
    `/api/v2/projects/${encodeURIComponent(projectId)}`,
    accessToken,
    userId,
  );
  if (!isE2Project(data)) {
    throw schemaError("The E2 project response did not match the API schema.");
  }
  return data;
}

export async function getE2ProjectState(
  accessToken: string,
  userId: string,
  projectId: string,
): Promise<ProjectState> {
  const data = await requestJson(
    `/api/v2/projects/${encodeURIComponent(projectId)}/state`,
    accessToken,
    userId,
  );
  if (!isProjectState(data)) {
    throw schemaError("The project state did not match the API schema.");
  }
  return data;
}

export async function listE2Conversations(
  accessToken: string,
  userId: string,
  projectId: string,
): Promise<E2Conversation[]> {
  const conversations: E2Conversation[] = [];
  let offset = 0;
  while (true) {
    const data = await requestJson(
      `/api/v2/projects/${encodeURIComponent(projectId)}/conversations?limit=100&offset=${offset}`,
      accessToken,
      userId,
    );
    if (!isOffsetPage(data) || !data.items.every(isE2Conversation)) {
      throw schemaError("The conversation list did not match the API schema.");
    }
    conversations.push(...data.items);
    if (data.next_offset === null) {
      return conversations;
    }
    if (data.next_offset <= offset) {
      throw schemaError("The conversation list returned an invalid page cursor.");
    }
    offset = data.next_offset;
  }
}

export async function createE2Conversation(
  accessToken: string,
  userId: string,
  projectId: string,
  title: string,
  clientRequestId: string,
): Promise<E2Conversation> {
  const data = await requestJson(
    `/api/v2/projects/${encodeURIComponent(projectId)}/conversations`,
    accessToken,
    userId,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, client_request_id: clientRequestId }),
    },
  );
  if (!isE2Conversation(data)) {
    throw schemaError("The created conversation did not match the API schema.");
  }
  return data;
}

export async function listE2Messages(
  accessToken: string,
  userId: string,
  projectId: string,
  conversationId: string,
): Promise<E2Message[]> {
  const messages: E2Message[] = [];
  let beforePosition: number | null = null;
  while (true) {
    const cursor = beforePosition === null ? "" : `&before_position=${beforePosition}`;
    const data = await requestJson(
      `/api/v2/projects/${encodeURIComponent(projectId)}/conversations/${encodeURIComponent(conversationId)}/messages?limit=100${cursor}`,
      accessToken,
      userId,
    );
    if (
      !isRecord(data) ||
      !Array.isArray(data.items) ||
      !data.items.every(isE2Message) ||
      (data.next_before_position !== null &&
        !isPositiveInteger(data.next_before_position))
    ) {
      throw schemaError("The message history did not match the API schema.");
    }
    messages.unshift(...data.items);
    if (data.next_before_position === null) {
      return messages;
    }
    if (
      beforePosition !== null &&
      data.next_before_position >= beforePosition
    ) {
      throw schemaError("The message history returned an invalid page cursor.");
    }
    beforePosition = data.next_before_position;
  }
}

export async function submitE2Message(
  accessToken: string,
  userId: string,
  projectId: string,
  conversationId: string,
  content: string,
  clientRequestId: string,
  expectedStateVersion: number,
): Promise<E2MessageSubmission> {
  const data = await requestJson(
    `/api/v2/projects/${encodeURIComponent(projectId)}/conversations/${encodeURIComponent(conversationId)}/messages`,
    accessToken,
    userId,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        content,
        client_request_id: clientRequestId,
        expected_state_version: expectedStateVersion,
        action: "message",
      }),
    },
  );
  if (
    !isRecord(data) ||
    !isE2Message(data.user_message) ||
    !isE2Task(data.task) ||
    typeof data.duplicate !== "boolean"
  ) {
    throw schemaError("The message submission did not match the API schema.");
  }
  return {
    user_message: data.user_message,
    task: data.task,
    duplicate: data.duplicate,
  };
}

export async function getE2Task(
  accessToken: string,
  userId: string,
  taskId: string,
): Promise<E2Task> {
  const data = await requestJson(
    `/api/v2/tasks/${encodeURIComponent(taskId)}`,
    accessToken,
    userId,
  );
  if (!isE2Task(data)) {
    throw schemaError("The task response did not match the API schema.");
  }
  return data;
}

export async function listE2TaskEvents(
  accessToken: string,
  userId: string,
  taskId: string,
): Promise<E2TaskEvent[]> {
  const events: E2TaskEvent[] = [];
  let afterEventId = 0;
  while (true) {
    const data = await requestJson(
      `/api/v2/tasks/${encodeURIComponent(taskId)}/events?limit=100&after_event_id=${afterEventId}`,
      accessToken,
      userId,
    );
    if (
      !isRecord(data) ||
      !Array.isArray(data.items) ||
      !data.items.every(isE2TaskEvent) ||
      (data.next_after_event_id !== null &&
        !isPositiveInteger(data.next_after_event_id))
    ) {
      throw schemaError("The task event history did not match the API schema.");
    }
    events.push(...data.items);
    if (data.next_after_event_id === null) {
      return events;
    }
    if (data.next_after_event_id <= afterEventId) {
      throw schemaError("The task event history returned an invalid page cursor.");
    }
    afterEventId = data.next_after_event_id;
  }
}

export async function listE2Proposals(
  accessToken: string,
  userId: string,
  projectId: string,
): Promise<E2Proposal[]> {
  const proposals: E2Proposal[] = [];
  let offset = 0;
  while (true) {
    const data = await requestJson(
      `/api/v2/projects/${encodeURIComponent(projectId)}/proposals?limit=100&offset=${offset}`,
      accessToken,
      userId,
    );
    if (!isOffsetPage(data) || !data.items.every(isE2Proposal)) {
      throw schemaError("The proposal list did not match the API schema.");
    }
    proposals.push(...data.items);
    if (data.next_offset === null) {
      return proposals;
    }
    if (data.next_offset <= offset) {
      throw schemaError("The proposal list returned an invalid page cursor.");
    }
    offset = data.next_offset;
  }
}

export async function decideE2Proposal(
  accessToken: string,
  userId: string,
  projectId: string,
  proposalId: string,
  decision: "approve" | "reject",
  expectedStateVersion: number,
  proposalDigest: string,
): Promise<E2ProposalDecision> {
  const data = await requestJson(
    `/api/v2/projects/${encodeURIComponent(projectId)}/proposals/${encodeURIComponent(proposalId)}/decision`,
    accessToken,
    userId,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        decision,
        expected_state_version: expectedStateVersion,
        proposal_digest: proposalDigest,
      }),
    },
  );
  if (
    !isRecord(data) ||
    !isProposalDecisionRecord(data.decision) ||
    !isProjectState(data.state)
  ) {
    throw schemaError("The proposal decision did not match the API schema.");
  }
  return { decision: data.decision, state: data.state };
}

export function createE2RequestId(): string {
  if (!globalThis.crypto?.randomUUID) {
    throw new Error("Secure request IDs are unavailable in this browser.");
  }
  return globalThis.crypto.randomUUID();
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
    throw schemaError("The server returned invalid JSON.");
  }
}

function isE2Project(value: unknown): value is E2Project {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.owner_id === "string" &&
    typeof value.title === "string" &&
    typeof value.description === "string" &&
    isProjectStatus(value.status) &&
    isProjectType(value.project_type) &&
    (typeof value.custom_project_type === "string" ||
      value.custom_project_type === null) &&
    typeof value.created_at === "string" &&
    typeof value.updated_at === "string"
  );
}

function isProjectType(value: unknown): value is ProjectType {
  return (
    value === "software_development" ||
    value === "website_development" ||
    value === "mobile_applications" ||
    value === "ai_ml" ||
    value === "data_science" ||
    value === "game_development" ||
    value === "automation_robotics" ||
    value === "hardware_engineering" ||
    value === "scientific_research" ||
    value === "academic_study" ||
    value === "business_startup" ||
    value === "marketing" ||
    value === "content_creation" ||
    value === "graphic_design" ||
    value === "ui_ux_design" ||
    value === "product_development" ||
    value === "event_planning" ||
    value === "career_development" ||
    value === "personal_goals" ||
    value === "education_teaching" ||
    value === "finance_budget_planning" ||
    value === "community_projects" ||
    value === "writing_publishing" ||
    value === "other"
  );
}

function isProjectState(value: unknown): value is ProjectState {
  return (
    isRecord(value) &&
    typeof value.project_id === "string" &&
    isNonNegativeInteger(value.version) &&
    value.schema_version === 1 &&
    Array.isArray(value.facts) &&
    value.facts.every(isProjectFact) &&
    Array.isArray(value.questions) &&
    value.questions.every(isProjectQuestion) &&
    Array.isArray(value.conflicts) &&
    value.conflicts.every(isProjectConflict) &&
    Array.isArray(value.recommendations) &&
    value.recommendations.every(isProjectRecommendation) &&
    Array.isArray(value.decisions) &&
    value.decisions.every(isProjectDecision)
  );
}

function isProjectFact(value: unknown): value is ProjectFact {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.category === "string" &&
    typeof value.field_key === "string" &&
    typeof value.detail === "string" &&
    typeof value.epistemic_class === "string" &&
    typeof value.status === "string"
  );
}

function isProjectQuestion(value: unknown): value is ProjectQuestion {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.question === "string" &&
    typeof value.why_it_matters === "string" &&
    isPositiveInteger(value.priority) &&
    typeof value.status === "string"
  );
}

function isProjectConflict(value: unknown): value is ProjectConflict {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.description === "string" &&
    typeof value.status === "string" &&
    (typeof value.resolution === "string" || value.resolution === null)
  );
}

function isProjectRecommendation(
  value: unknown,
): value is ProjectRecommendation {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.title === "string" &&
    typeof value.recommendation === "string" &&
    typeof value.rationale === "string" &&
    typeof value.status === "string"
  );
}

function isProjectDecision(value: unknown): value is ProjectDecision {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.choice === "string" &&
    (typeof value.rationale === "string" || value.rationale === null) &&
    typeof value.approved_at === "string" &&
    isPositiveInteger(value.state_version)
  );
}

function isE2Conversation(value: unknown): value is E2Conversation {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.project_id === "string" &&
    typeof value.created_by === "string" &&
    typeof value.title === "string" &&
    (value.status === "active" || value.status === "archived") &&
    isNonNegativeInteger(value.message_count) &&
    typeof value.created_at === "string" &&
    typeof value.updated_at === "string"
  );
}

function isE2Message(value: unknown): value is E2Message {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.project_id === "string" &&
    typeof value.conversation_id === "string" &&
    (typeof value.task_id === "string" || value.task_id === null) &&
    isNonNegativeInteger(value.position) &&
    (value.role === "user" || value.role === "assistant") &&
    typeof value.content === "string" &&
    typeof value.client_request_id === "string" &&
    typeof value.created_at === "string"
  );
}

function isE2Task(value: unknown): value is E2Task {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.project_id === "string" &&
    (typeof value.conversation_id === "string" || value.conversation_id === null) &&
    typeof value.task_type === "string" &&
    isTaskStatus(value.status) &&
    (typeof value.error_code === "string" || value.error_code === null) &&
    (typeof value.error_detail === "string" || value.error_detail === null) &&
    typeof value.created_at === "string" &&
    typeof value.updated_at === "string" &&
    (typeof value.completed_at === "string" || value.completed_at === null)
  );
}

function isTaskStatus(value: unknown): value is E2TaskStatus {
  return (
    value === "queued" ||
    value === "running" ||
    value === "waiting_approval" ||
    value === "cancel_requested" ||
    value === "completed" ||
    value === "failed" ||
    value === "cancelled"
  );
}

function isE2TaskEvent(value: unknown): value is E2TaskEvent {
  return (
    isRecord(value) &&
    isPositiveInteger(value.event_id) &&
    typeof value.event_type === "string" &&
    typeof value.occurred_at === "string" &&
    isNonNegativeInteger(value.attempt) &&
    typeof value.stage === "string" &&
    isRecord(value.payload)
  );
}

function isOffsetPage(
  value: unknown,
): value is { items: unknown[]; next_offset: number | null } {
  return (
    isRecord(value) &&
    Array.isArray(value.items) &&
    (value.next_offset === null || isNonNegativeInteger(value.next_offset))
  );
}

function isE2Proposal(value: unknown): value is E2Proposal {
  return (
    isRecord(value) &&
    isRecord(value.proposal) &&
    typeof value.proposal.proposal_id === "string" &&
    isNonNegativeInteger(value.proposal.base_state_version) &&
    (value.proposal.author_type === "model" ||
      value.proposal.author_type === "user" ||
      value.proposal.author_type === "system") &&
    typeof value.proposal.proposal_digest === "string" &&
    Array.isArray(value.proposal.operations) &&
    value.proposal.operations.every(isRecord) &&
    (value.status === "pending" ||
      value.status === "approved" ||
      value.status === "rejected" ||
      value.status === "superseded")
  );
}

function isProposalDecisionRecord(
  value: unknown,
): value is E2ProposalDecision["decision"] {
  return (
    isRecord(value) &&
    typeof value.proposal_id === "string" &&
    (value.decision === "approve" || value.decision === "reject") &&
    isNonNegativeInteger(value.expected_state_version) &&
    typeof value.proposal_digest === "string" &&
    (typeof value.rationale === "string" || value.rationale === null)
  );
}

function isProjectStatus(value: unknown): value is Project["status"] {
  return (
    value === "draft" ||
    value === "active" ||
    value === "completed" ||
    value === "archived"
  );
}

function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 0;
}

function isPositiveInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value > 0;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function schemaError(message: string): ApiError {
  return new ApiError(message, 502);
}
