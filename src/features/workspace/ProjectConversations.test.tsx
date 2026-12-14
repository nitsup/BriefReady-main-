import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ProjectConversations } from "./ProjectConversations";
import {
  createE2Conversation,
  createE2RequestId,
  listE2Conversations,
  listE2Messages,
  listE2TaskEvents,
  submitE2Message,
} from "../../services/e2";

vi.mock("../../services/e2", () => ({
  createE2Conversation: vi.fn(),
  createE2RequestId: vi.fn(),
  getE2Task: vi.fn(),
  listE2Conversations: vi.fn(),
  listE2Messages: vi.fn(),
  listE2TaskEvents: vi.fn(),
  submitE2Message: vi.fn(),
}));

const conversation = {
  id: "conversation-1",
  project_id: "project-1",
  created_by: "user-1",
  title: "Website discussion",
  status: "active" as const,
  message_count: 0,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const submitted = {
  user_message: {
    id: "message-1",
    project_id: "project-1",
    conversation_id: "conversation-1",
    task_id: "task-1",
    position: 1,
    role: "user" as const,
    content: "Add a contact page.",
    client_request_id: "message-request-1",
    created_at: "2026-01-01T00:00:00Z",
  },
  task: {
    id: "task-1",
    project_id: "project-1",
    conversation_id: "conversation-1",
    task_type: "answer_discovery",
    status: "queued" as const,
    error_code: null,
    error_detail: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    completed_at: null,
  },
  duplicate: false,
};

function renderConversations(stateVersion: number | null = 2) {
  return render(
    <ProjectConversations
      accessToken="user-jwt"
      projectId="project-1"
      stateVersion={stateVersion}
      userId="user-1"
    />,
  );
}

describe("ProjectConversations", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listE2Conversations).mockResolvedValue([conversation]);
    vi.mocked(listE2Messages).mockResolvedValue([]);
    vi.mocked(listE2TaskEvents).mockResolvedValue([
      {
        event_id: 1,
        event_type: "task_queued",
        occurred_at: "2026-01-01T00:00:00Z",
        attempt: 0,
        stage: "queued",
        payload: {},
      },
    ]);
    vi.mocked(createE2RequestId).mockReturnValue("message-request-1");
    vi.mocked(submitE2Message).mockResolvedValue(submitted);
  });

  it("persists a message with the current state version and shows queued status honestly", async () => {
    const user = userEvent.setup();
    renderConversations();

    const message = await screen.findByLabelText("Message");
    await user.type(message, "Add a contact page.");
    await user.click(screen.getByRole("button", { name: "Submit message" }));

    expect(submitE2Message).toHaveBeenCalledWith(
      "user-jwt",
      "user-1",
      "project-1",
      "conversation-1",
      "Add a contact page.",
      "message-request-1",
      2,
    );
    expect(await screen.findByRole("heading", { name: /Processing status/ }))
      .toBeInTheDocument();
    expect(screen.getByText(/does not generate an assistant response/i))
      .toBeInTheDocument();
    expect(screen.getByText(/task queued/)).toBeInTheDocument();
  });

  it("reuses the idempotency key when retrying unchanged message content", async () => {
    const user = userEvent.setup();
    vi.mocked(submitE2Message)
      .mockRejectedValueOnce(new Error("Request timed out."))
      .mockResolvedValueOnce(submitted);
    renderConversations();

    await user.type(
      await screen.findByLabelText("Message"),
      "Add a contact page.",
    );
    await user.click(screen.getByRole("button", { name: "Submit message" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Request timed out.",
    );
    await user.click(screen.getByRole("button", { name: "Submit message" }));

    expect(await screen.findByRole("heading", { name: /Processing status/ }))
      .toBeInTheDocument();
    expect(createE2RequestId).toHaveBeenCalledOnce();
    expect(submitE2Message).toHaveBeenNthCalledWith(
      1,
      "user-jwt",
      "user-1",
      "project-1",
      "conversation-1",
      "Add a contact page.",
      "message-request-1",
      2,
    );
    expect(submitE2Message).toHaveBeenNthCalledWith(
      2,
      "user-jwt",
      "user-1",
      "project-1",
      "conversation-1",
      "Add a contact page.",
      "message-request-1",
      2,
    );
  });

  it("creates a conversation using a client request ID", async () => {
    const user = userEvent.setup();
    vi.mocked(listE2Conversations).mockResolvedValueOnce([]).mockResolvedValue([conversation]);
    vi.mocked(createE2Conversation).mockResolvedValue(conversation);
    vi.mocked(createE2RequestId).mockReturnValue("conversation-request-1");
    renderConversations();

    await user.click(
      await screen.findByRole("button", { name: "New conversation" }),
    );

    expect(createE2Conversation).toHaveBeenCalledWith(
      "user-jwt",
      "user-1",
      "project-1",
      "Project conversation",
      "conversation-request-1",
    );
    expect(await screen.findByLabelText("Conversation history"))
      .toBeInTheDocument();
  });
});
