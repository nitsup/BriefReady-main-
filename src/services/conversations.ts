import { ApiError, authenticatedFetch, throwApiError } from "./api";

export type ConversationStatus = "active" | "archived";
export type ConversationRole = "user" | "assistant";
export type SuggestionStatus = "pending" | "approved" | "rejected";

export interface DiscoveryEvidence {
  source: "conversation_message" | "project_description";
  message_id: string | null;
  project_id: string | null;
  quote: string;
}

export interface ConfirmedInformation {
  detail: string;
  confirmation: "user_stated" | "user_approved";
  evidence: DiscoveryEvidence[];
  suggestion_id: string | null;
}

export interface DiscoveryAssumption {
  id: string;
  statement: string;
  rationale: string;
  evidence: DiscoveryEvidence[];
}

export interface DiscoveryConflict {
  id: string;
  description: string;
  evidence: DiscoveryEvidence[];
}

export interface DiscoverySuggestion {
  id: string;
  statement: string;
  rationale: string;
  status: SuggestionStatus;
}

export interface DiscoveryState {
  version: number;
  confirmed: ConfirmedInformation[];
  unresolved_questions: string[];
  assumptions: DiscoveryAssumption[];
  conflicts: DiscoveryConflict[];
  suggestions: DiscoverySuggestion[];
}

export interface ConversationSummary {
  id: string;
  project_id: string;
  title: string;
  status: ConversationStatus;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface Conversation extends ConversationSummary {
  state: DiscoveryState;
}

export interface ConversationMessage {
  id: string;
  conversation_id: string;
  position: number;
  role: ConversationRole;
  content: string;
  client_request_id: string;
  state_version: number;
  created_at: string;
}

export interface ConversationDetail {
  conversation: Conversation;
  messages: ConversationMessage[];
}

export interface ConversationTurn {
  conversation: Conversation;
  user_message: ConversationMessage;
  assistant_message: ConversationMessage;
}

export async function listConversations(
  accessToken: string,
  userId: string,
  projectId: string,
  signal?: AbortSignal,
): Promise<ConversationSummary[]> {
  const data = await requestJson(
    projectConversationsPath(projectId),
    accessToken,
    userId,
    { signal },
  );
  if (!Array.isArray(data) || !data.every(isConversationSummary)) {
    throw new ApiError("The conversation list did not match the API schema.", 502);
  }
  return data;
}

export async function createConversation(
  accessToken: string,
  userId: string,
  projectId: string,
  title = "New conversation",
): Promise<Conversation> {
  const data = await requestJson(
    projectConversationsPath(projectId),
    accessToken,
    userId,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    },
  );
  if (!isConversation(data)) {
    throw new ApiError("The created conversation did not match the API schema.", 502);
  }
  return data;
}

export async function getConversation(
  accessToken: string,
  userId: string,
  projectId: string,
  conversationId: string,
  signal?: AbortSignal,
): Promise<ConversationDetail> {
  const data = await requestJson(
    conversationPath(projectId, conversationId),
    accessToken,
    userId,
    { signal },
  );
  if (!isConversationDetail(data)) {
    throw new ApiError("The conversation did not match the API schema.", 502);
  }
  return data;
}

export async function updateConversation(
  accessToken: string,
  userId: string,
  projectId: string,
  conversationId: string,
  update: { title?: string; status?: ConversationStatus },
): Promise<Conversation> {
  const data = await requestJson(
    conversationPath(projectId, conversationId),
    accessToken,
    userId,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(update),
    },
  );
  if (!isConversation(data)) {
    throw new ApiError("The updated conversation did not match the API schema.", 502);
  }
  return data;
}

export async function sendConversationMessage(
  accessToken: string,
  userId: string,
  projectId: string,
  conversationId: string,
  message: {
    content: string;
    client_request_id: string;
    expected_version: number;
  },
  signal?: AbortSignal,
): Promise<ConversationTurn> {
  const data = await requestJson(
    `${conversationPath(projectId, conversationId)}/messages`,
    accessToken,
    userId,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(message),
      signal,
    },
  );
  if (!isConversationTurn(data)) {
    throw new ApiError("The conversation reply did not match the API schema.", 502);
  }
  return data;
}

export async function decideSuggestion(
  accessToken: string,
  userId: string,
  projectId: string,
  conversationId: string,
  suggestionId: string,
  decision: { status: "approved" | "rejected"; expected_version: number },
): Promise<Conversation> {
  const data = await requestJson(
    `${conversationPath(projectId, conversationId)}/suggestions/${encodeURIComponent(suggestionId)}`,
    accessToken,
    userId,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(decision),
    },
  );
  if (!isConversation(data)) {
    throw new ApiError("The suggestion update did not match the API schema.", 502);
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

function projectConversationsPath(projectId: string): string {
  return `/api/projects/${encodeURIComponent(projectId)}/conversations`;
}

function conversationPath(projectId: string, conversationId: string): string {
  return `${projectConversationsPath(projectId)}/${encodeURIComponent(conversationId)}`;
}

function isConversationSummary(value: unknown): value is ConversationSummary {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.project_id === "string" &&
    typeof value.title === "string" &&
    isConversationStatus(value.status) &&
    typeof value.version === "number" &&
    typeof value.created_at === "string" &&
    typeof value.updated_at === "string"
  );
}

function isConversation(value: unknown): value is Conversation {
  if (!isRecord(value) || !isConversationSummary(value)) {
    return false;
  }
  const state = value.state;
  return isDiscoveryState(state) && state.version === value.version;
}

function isConversationMessage(value: unknown): value is ConversationMessage {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.conversation_id === "string" &&
    typeof value.position === "number" &&
    (value.role === "user" || value.role === "assistant") &&
    typeof value.content === "string" &&
    typeof value.client_request_id === "string" &&
    typeof value.state_version === "number" &&
    typeof value.created_at === "string"
  );
}

function isConversationDetail(value: unknown): value is ConversationDetail {
  return (
    isRecord(value) &&
    isConversation(value.conversation) &&
    Array.isArray(value.messages) &&
    value.messages.every(isConversationMessage)
  );
}

function isConversationTurn(value: unknown): value is ConversationTurn {
  return (
    isRecord(value) &&
    isConversation(value.conversation) &&
    isConversationMessage(value.user_message) &&
    value.user_message.role === "user" &&
    isConversationMessage(value.assistant_message) &&
    value.assistant_message.role === "assistant"
  );
}

function isDiscoveryState(value: unknown): value is DiscoveryState {
  return (
    isRecord(value) &&
    typeof value.version === "number" &&
    Array.isArray(value.confirmed) &&
    value.confirmed.every(isConfirmedInformation) &&
    Array.isArray(value.unresolved_questions) &&
    value.unresolved_questions.every((question) => typeof question === "string") &&
    Array.isArray(value.assumptions) &&
    value.assumptions.every(isDiscoveryAssumption) &&
    Array.isArray(value.conflicts) &&
    value.conflicts.every(isDiscoveryConflict) &&
    Array.isArray(value.suggestions) &&
    value.suggestions.every(isDiscoverySuggestion)
  );
}

function isConfirmedInformation(value: unknown): value is ConfirmedInformation {
  if (
    !isRecord(value) ||
    typeof value.detail !== "string" ||
    !Array.isArray(value.evidence) ||
    !value.evidence.every(isDiscoveryEvidence)
  ) {
    return false;
  }
  if (value.confirmation === "user_stated") {
    return value.evidence.length > 0 && value.suggestion_id === null;
  }
  return (
    value.confirmation === "user_approved" &&
    typeof value.suggestion_id === "string"
  );
}

function isDiscoveryEvidence(value: unknown): value is DiscoveryEvidence {
  return (
    isRecord(value) &&
    (value.source === "conversation_message" ||
      value.source === "project_description") &&
    (value.message_id === null || typeof value.message_id === "string") &&
    (value.project_id === null || typeof value.project_id === "string") &&
    typeof value.quote === "string" &&
    ((value.source === "conversation_message" &&
      typeof value.message_id === "string" &&
      value.project_id === null) ||
      (value.source === "project_description" &&
        value.message_id === null &&
        typeof value.project_id === "string"))
  );
}

function isDiscoveryAssumption(value: unknown): value is DiscoveryAssumption {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.statement === "string" &&
    typeof value.rationale === "string" &&
    Array.isArray(value.evidence) &&
    value.evidence.every(isDiscoveryEvidence)
  );
}

function isDiscoveryConflict(value: unknown): value is DiscoveryConflict {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.description === "string" &&
    Array.isArray(value.evidence) &&
    value.evidence.length >= 2 &&
    value.evidence.every(isDiscoveryEvidence)
  );
}

function isDiscoverySuggestion(value: unknown): value is DiscoverySuggestion {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.statement === "string" &&
    typeof value.rationale === "string" &&
    (value.status === "pending" ||
      value.status === "approved" ||
      value.status === "rejected")
  );
}

function isConversationStatus(value: unknown): value is ConversationStatus {
  return value === "active" || value === "archived";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
