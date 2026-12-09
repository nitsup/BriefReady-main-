import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  createConversation,
  decideSuggestion,
  getConversation,
  listConversations,
  sendConversationMessage,
  updateConversation,
  type Conversation,
  type ConversationDetail,
  type ConversationTurn,
} from "../../services/conversations";
import { ProjectConversations } from "./ProjectConversations";

vi.mock("../../services/conversations", () => ({
  createConversation: vi.fn(),
  decideSuggestion: vi.fn(),
  getConversation: vi.fn(),
  listConversations: vi.fn(),
  sendConversationMessage: vi.fn(),
  updateConversation: vi.fn(),
}));

vi.mock("./ProjectPlans", () => ({
  ProjectPlans: () => null,
}));

const state: Conversation["state"] = {
  version: 0,
  confirmed: [
    {
      detail: "Build a website.",
      confirmation: "user_stated",
      evidence: [
        {
          source: "conversation_message",
          message_id: "message-user-1",
          project_id: null,
          quote: "Build a website.",
        },
      ],
      suggestion_id: null,
    },
  ],
  unresolved_questions: ["Who is the primary audience?"],
  assumptions: [
    {
      id: "assumption-1",
      statement: "The website may include a portfolio.",
      rationale: "The project is for artists.",
      evidence: [],
    },
  ],
  conflicts: [],
  suggestions: [
    {
      id: "suggestion-1",
      statement: "Consider a portfolio gallery.",
      rationale: "It may help visitors explore the work.",
      status: "pending",
    },
  ],
  understanding: {
    primary_domain: "Web publishing",
    secondary_domains: [{ domain: "Portfolio", rationale: "Artist work display" }],
    objective: "Help independent artists share their work",
    intended_users: "Independent artists",
    stage: "idea",
    main_problem: "Work is hard to discover",
    expected_outcome: "A portfolio website",
    selected_type_fit: "uncertain",
    suggested_project_type: "ui_ux_design",
    suggested_custom_project_type: null,
    confidence: 0.72,
  },
  facts: [
    {
      category: "domain_detail",
      classification: "confirmed",
      status: "confirmed",
      detail: "Independent artists are the intended audience.",
      evidence: [
        {
          source: "conversation_message",
          message_id: "message-user-1",
          project_id: null,
          quote: "independent artists",
        },
      ],
    },
  ],
  readiness: "provisional_ready",
  next_question_priority: "high",
};

const conversation: Conversation = {
  id: "conversation-1",
  project_id: "project-1",
  title: "Discovery",
  status: "active",
  version: state.version,
  state,
  created_at: "2026-12-08T10:00:00Z",
  updated_at: "2026-12-08T10:00:00Z",
};

const userMessage = {
  id: "message-user-1",
  conversation_id: conversation.id,
  position: 1,
  role: "user" as const,
  content: "Build a website.",
  client_request_id: "request-1",
  state_version: 1,
  created_at: "2026-12-08T10:01:00Z",
};

const assistantMessage = {
  id: "message-assistant-1",
  conversation_id: conversation.id,
  position: 2,
  role: "assistant" as const,
  content: "Who is the primary audience?",
  client_request_id: "request-1",
  state_version: 1,
  created_at: "2026-12-08T10:01:01Z",
};

function detailFor(record: Conversation): ConversationDetail {
  return {
    conversation: record,
    messages:
      record.id === conversation.id ? [userMessage, assistantMessage] : [],
  };
}

function turnFor(record: Conversation): ConversationTurn {
  return {
    conversation: record,
    user_message: {
      ...userMessage,
      id: "message-user-2",
      position: 3,
      content: "The audience is independent artists.",
      client_request_id: "request-new",
      state_version: 1,
    },
    assistant_message: {
      ...assistantMessage,
      id: "message-assistant-2",
      position: 4,
      content: "What should visitors be able to do?",
      client_request_id: "request-new",
      state_version: 1,
    },
  };
}

describe("ProjectConversations", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listConversations).mockResolvedValue([conversation]);
    vi.mocked(getConversation).mockResolvedValue(detailFor(conversation));
    vi.mocked(updateConversation).mockImplementation(
      async (_token, _user, _project, _id, update) => ({
        ...conversation,
        ...update,
        state: conversation.state,
      }),
    );
    vi.mocked(decideSuggestion).mockResolvedValue({
      ...conversation,
      version: 1,
      state: {
        ...state,
        version: 1,
        confirmed: [
          ...state.confirmed,
          {
            detail: "Consider a portfolio gallery.",
            confirmation: "user_approved",
            evidence: [],
            suggestion_id: "suggestion-1",
          },
        ],
        suggestions: [
          { ...state.suggestions[0], status: "approved" },
        ],
      },
    });
  });

  it("restores conversation messages and separates evidence, assumptions, and proposals", async () => {
    render(
      <ProjectConversations
        accessToken="user-token"
        projectId="project-1"
        userId="user-1"
      />,
    );

    await waitFor(() => {
      expect(getConversation).toHaveBeenCalledWith(
        "user-token",
        "user-1",
        "project-1",
        "conversation-1",
        expect.any(AbortSignal),
      );
    });
    expect(await screen.findAllByText("Build a website.")).not.toHaveLength(0);
    expect(
      screen.getAllByText("Who is the primary audience?").length,
    ).toBeGreaterThan(0);
    expect(screen.getByText("Stated by user")).toBeInTheDocument();
    expect(screen.getByText("The website may include a portfolio.")).toBeInTheDocument();
    expect(screen.getByText("What Brief Ready understands")).toBeInTheDocument();
    expect(screen.getByText("Help independent artists share their work")).toBeInTheDocument();
    expect(screen.getByText(/Type-fit suggestion · not applied/)).toBeInTheDocument();
    expect(screen.getByText("Independent artists are the intended audience.")).toBeInTheDocument();
    expect(screen.getByText("Next question priority:")).toBeInTheDocument();
    expect(
      screen.getByText("Pending your approval — not confirmed"),
    ).toBeInTheDocument();
    expect(decideSuggestion).not.toHaveBeenCalled();
    expect(
      screen.getByRole("link", { name: "“Build a website.”" }),
    ).toHaveAttribute("href", "#message-message-user-1");
    expect(listConversations).toHaveBeenCalledWith(
      "user-token",
      "user-1",
      "project-1",
      expect.any(AbortSignal),
    );
  });

  it("sends a skip action instead of a fabricated project fact", async () => {
    const user = userEvent.setup();
    vi.mocked(sendConversationMessage).mockResolvedValue(
      turnFor({ ...conversation, version: 1, state: { ...state, version: 1 } }),
    );
    vi.spyOn(globalThis.crypto, "randomUUID").mockReturnValue(
      "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
    );
    render(
      <ProjectConversations
        accessToken="user-token"
        projectId="project-1"
        userId="user-1"
      />,
    );
    await screen.findAllByText("Build a website.");
    await user.click(screen.getByRole("button", { name: "Skip this question" }));

    await waitFor(() => {
      expect(sendConversationMessage).toHaveBeenCalledWith(
        "user-token",
        "user-1",
        "project-1",
        "conversation-1",
        {
          action: "skip_question",
          content: "Skip this question",
          client_request_id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
          expected_version: conversation.version,
        },
        expect.any(AbortSignal),
      );
    });
  });

  it("creates/switches conversations and persists a turn", { timeout: 15_000 }, async () => {
    const user = userEvent.setup();
    const secondConversation: Conversation = {
      ...conversation,
      id: "conversation-2",
      title: "Follow-up",
      state: { ...state, version: 0 },
    };
    vi.mocked(createConversation).mockResolvedValue(secondConversation);
    vi.mocked(getConversation).mockImplementation(async (_token, _user, _project, id) =>
      detailFor(id === secondConversation.id ? secondConversation : conversation),
    );
    vi.mocked(sendConversationMessage).mockResolvedValue(
      turnFor({
        ...secondConversation,
        version: 1,
        state: { ...state, version: 1 },
      }),
    );
    vi.spyOn(globalThis.crypto, "randomUUID").mockReturnValue(
      "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    );

    render(
      <ProjectConversations
        accessToken="user-token"
        projectId="project-1"
        userId="user-1"
      />,
    );

    await screen.findAllByText("Build a website.");
    await user.click(screen.getByRole("button", { name: "New conversation" }));
    await screen.findByRole("option", { name: "Follow-up" });
    expect(
      await screen.findByText(/Start with the project details you want to clarify/),
    ).toBeInTheDocument();

    await user.type(
      screen.getByRole("textbox", { name: "Your message" }),
      "The audience is independent artists.",
    );
    await user.click(screen.getByRole("button", { name: "Send message" }));

    await waitFor(() => {
      expect(sendConversationMessage).toHaveBeenCalledWith(
        "user-token",
        "user-1",
        "project-1",
        "conversation-2",
        {
          action: "message",
          content: "The audience is independent artists.",
          client_request_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
          expected_version: 0,
        },
        expect.any(AbortSignal),
      );
    }, { timeout: 15_000 });
    expect(
      await screen.findByText("What should visitors be able to do?"),
    ).toBeInTheDocument();
  });

  it("retries failed sends with the same key", { timeout: 15_000 }, async () => {
    const user = userEvent.setup();
    vi.mocked(sendConversationMessage)
      .mockRejectedValueOnce(new Error("The AI provider is unavailable."))
      .mockResolvedValueOnce(turnFor({ ...conversation, version: 1, state: { ...state, version: 1 } }));
    vi.spyOn(globalThis.crypto, "randomUUID").mockReturnValue(
      "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
    );

    render(
      <ProjectConversations
        accessToken="user-token"
        projectId="project-1"
        userId="user-1"
      />,
    );

    await screen.findAllByText("Build a website.");
    const input = screen.getByRole("textbox", { name: "Your message" });
    await user.type(input, "Please clarify the timeline.");
    await user.click(screen.getByRole("button", { name: "Send message" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The AI provider is unavailable.",
    );
    expect(input).toHaveValue("Please clarify the timeline.");

    await user.click(screen.getByRole("button", { name: "Retry message" }));
    await waitFor(() => {
      expect(sendConversationMessage).toHaveBeenCalledTimes(2);
    });
    expect(vi.mocked(sendConversationMessage).mock.calls[0][4]).toEqual(
      vi.mocked(sendConversationMessage).mock.calls[1][4],
    );
  });

  it("marks a suggestion confirmed only after explicit user approval", async () => {
    const user = userEvent.setup();
    render(
      <ProjectConversations
        accessToken="user-token"
        projectId="project-1"
        userId="user-1"
      />,
    );

    const proposal = await screen.findByText("Consider a portfolio gallery.");
    const proposalCard = proposal.closest("li");
    expect(proposalCard).not.toBeNull();
    await user.click(
      within(proposalCard as HTMLElement).getByRole("button", {
        name: "Approve",
      }),
    );

    expect(
      await screen.findByText("You approved this suggestion"),
    ).toBeInTheDocument();
    expect(screen.getByText("Approved by user")).toBeInTheDocument();
    expect(decideSuggestion).toHaveBeenCalledWith(
      "user-token",
      "user-1",
      "project-1",
      "conversation-1",
      "suggestion-1",
      { status: "approved", expected_version: 0 },
    );
  });
});
