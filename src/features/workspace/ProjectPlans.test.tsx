import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  createProjectPlan,
  getProjectPlan,
  listProjectPlans,
  type ProjectPlan,
} from "../../services/plans";
import type { Conversation } from "../../services/conversations";
import { ProjectPlans } from "./ProjectPlans";

vi.mock("../../services/plans", () => ({
  createProjectPlan: vi.fn(),
  getProjectPlan: vi.fn(),
  listProjectPlans: vi.fn(),
}));

const plan: ProjectPlan = {
  id: "plan-1",
  project_id: "project-1",
  conversation_id: "conversation-1",
  revision: 1,
  status: "ready_for_review",
  format: "roadmap",
  title: "Artist website roadmap",
  objective: "Help independent artists share their work.",
  recommendation: "Start with a portfolio and contact flow.",
  rationale: "These features address the stated discovery problem.",
  elements: [{ title: "Portfolio", detail: "A curated work gallery." }],
  sections: [{ title: "Audience", content: "Independent artists" }],
  milestones: [
    {
      title: "Discovery",
      tasks: [
        {
          title: "Confirm gallery needs",
          acceptance_criteria: ["A gallery structure is approved."],
          estimate: "2 days",
        },
      ],
    },
  ],
  provider: "adaption",
  provider_metadata: { model: "configured-provider" },
  created_at: "2026-12-08T10:00:00Z",
};

const provisionalPlan: ProjectPlan = {
  ...plan,
  id: "plan-2",
  revision: 2,
  status: "provisional",
  title: "Provisional artist website roadmap",
  created_at: "2026-12-09T10:00:00Z",
};

const conversation: Conversation = {
  id: "conversation-1",
  project_id: "project-1",
  title: "Discovery",
  status: "active",
  version: 4,
  created_at: "2026-12-08T10:00:00Z",
  updated_at: "2026-12-08T10:00:00Z",
  state: {
    version: 4,
    confirmed: [],
    unresolved_questions: ["What should visitors do?"],
    assumptions: [],
    conflicts: [],
    suggestions: [],
    understanding: null,
    facts: [],
    readiness: "provisional_ready",
    next_question_priority: "Define the visitor's primary action",
  },
};

describe("ProjectPlans", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listProjectPlans).mockResolvedValue([plan]);
    vi.mocked(getProjectPlan).mockImplementation(async (_token, _user, _project, id) =>
      id === provisionalPlan.id ? provisionalPlan : plan,
    );
    vi.mocked(createProjectPlan).mockResolvedValue(provisionalPlan);
  });

  it("renders a plan with its review status and generated milestones", async () => {
    render(
      <ProjectPlans
        accessToken="user-token"
        conversation={{ ...conversation, state: { ...conversation.state, readiness: "ready" } }}
        projectId="project-1"
        userId="user-1"
      />,
    );

    expect(await screen.findByText("Artist website roadmap")).toBeInTheDocument();
    expect(screen.getByText("Ready for review")).toBeInTheDocument();
    expect(screen.getByText("Relevant elements")).toBeInTheDocument();
    expect(screen.getByText("A curated work gallery.")).toBeInTheDocument();
    expect(screen.getByText("A gallery structure is approved.")).toBeInTheDocument();
    expect(screen.getByText("Provider metadata")).toBeInTheDocument();
  });

  it("creates a provisional plan only after explicit action and preserves revision history", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis.crypto, "randomUUID").mockReturnValue(
      "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
    );
    vi.mocked(listProjectPlans).mockResolvedValue([plan, provisionalPlan]);
    render(
      <ProjectPlans
        accessToken="user-token"
        conversation={conversation}
        projectId="project-1"
        userId="user-1"
      />,
    );

    expect(createProjectPlan).not.toHaveBeenCalled();
    expect(
      await screen.findByRole("button", { name: "Generate provisional plan" }),
    ).toBeEnabled();
    expect(screen.getByRole("combobox", { name: "Plan history" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Generate provisional plan" }));

    await waitFor(() => {
      expect(createProjectPlan).toHaveBeenCalledWith(
        "user-token",
        "user-1",
        "project-1",
        {
          conversation_id: "conversation-1",
          expected_conversation_version: 4,
          client_request_id: "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
          allow_provisional: true,
        },
      );
    });
    expect(await screen.findByText("Provisional artist website roadmap")).toBeInTheDocument();
    expect(screen.getByText("Provisional", { selector: "span" })).toBeInTheDocument();

    await user.selectOptions(screen.getByRole("combobox", { name: "Plan history" }), "plan-1");
    expect(await screen.findByText("Artist website roadmap")).toBeInTheDocument();
    expect(getProjectPlan).toHaveBeenCalledWith(
      "user-token",
      "user-1",
      "project-1",
      "plan-1",
      expect.any(AbortSignal),
    );
  });

  it("does not enable plan generation before discovery readiness", async () => {
    render(
      <ProjectPlans
        accessToken="user-token"
        conversation={{
          ...conversation,
          state: { ...conversation.state, readiness: "needs_discovery" },
        }}
        projectId="project-1"
        userId="user-1"
      />,
    );
    expect(await screen.findByRole("button", { name: "Continue discovery first" })).toBeDisabled();
  });

  it("does not replace the selected plan when a generation response is stale", async () => {
    const user = userEvent.setup();
    let resolveGeneration!: (record: ProjectPlan) => void;
    vi.mocked(createProjectPlan).mockReturnValue(
      new Promise((resolve) => {
        resolveGeneration = resolve;
      }),
    );
    const initialProps = {
      accessToken: "user-token",
      conversation,
      projectId: "project-1",
      userId: "user-1",
    };
    const { rerender } = render(<ProjectPlans {...initialProps} />);
    expect(await screen.findByText("Artist website roadmap")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Generate provisional plan" }));
    rerender(
      <ProjectPlans
        {...initialProps}
        conversation={{ ...conversation, id: "conversation-2" }}
      />,
    );

    await act(async () => {
      resolveGeneration(provisionalPlan);
    });

    expect(screen.getByText("Artist website roadmap")).toBeInTheDocument();
    expect(screen.queryByText("Provisional artist website roadmap")).not.toBeInTheDocument();
    expect(
      screen.getByRole("option", { name: /Revision 2/ }),
    ).toBeInTheDocument();
  });
});
