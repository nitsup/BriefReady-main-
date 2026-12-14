import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { waitFor } from "@testing-library/react";
import type { AnalyzeResponse } from "../../types/analysis";
import { AccountSettingsPage } from "../settings/AccountSettingsPage";
import { AnalysisWorkspace, WorkspacePage } from "./WorkspacePage";
import {
  listAnalysisRuns,
  type AnalysisRun,
  type Project,
} from "../../services/projects";
import {
  getE2Project,
  getE2ProjectState,
  listE2Conversations,
  listE2Messages,
  listE2Proposals,
} from "../../services/e2";

vi.mock("../../app/AuthSession", () => ({
  useAuthSession: () => ({
    session: {
      access_token: "test-user-jwt",
      user: { id: "user-1", email: "person@example.com" },
    },
  }),
}));

vi.mock("../../services/projects", () => ({
  listAnalysisRuns: vi.fn(),
}));

vi.mock("../../services/e2", () => ({
  getE2Project: vi.fn(),
  getE2ProjectState: vi.fn(),
  listE2Conversations: vi.fn(),
  listE2Messages: vi.fn(),
  listE2Proposals: vi.fn(),
  createE2Conversation: vi.fn(),
  createE2RequestId: vi.fn(),
  submitE2Message: vi.fn(),
  getE2Task: vi.fn(),
  listE2TaskEvents: vi.fn(),
  decideE2Proposal: vi.fn(),
}));

const response: AnalyzeResponse = {
  original_text: "Build a website with a contact page. Make it modern.",
  preset: "website",
  confirmed: [
    {
      detail: "Build a website with a contact page.",
      quote: "Build a website with a contact page.",
      quote_verified: true,
      start_index: 0,
      end_index: 42,
    },
  ],
  unclear: [
    {
      phrase: "modern",
      quote: "modern",
      reason: "The visual style is subjective.",
      quote_verified: true,
      start_index: 51,
      end_index: 57,
    },
  ],
  missing: ["Budget or budget range"],
  draft_brief: {
    text: "Confirmed requirements:\n- Build a website.",
    email_text: "Subject: Brief\nPlease review.",
    whatsapp_text: "Here is the draft brief.",
  },
  deliverables_checklist: [
    {
      item: "Build a website with a contact page.",
      status: "confirmed",
      source_quote: "Build a website with a contact page.",
    },
    {
      item: "Budget or budget range: To be confirmed",
      status: "to_be_confirmed",
      source_quote: null,
    },
  ],
  client_questions: [
    {
      priority: 1,
      topic: "Budget or budget range",
      question: "What budget should we plan around?",
      email_text: "Could you clarify your budget?",
      whatsapp_text: "What budget should we plan around?",
    },
  ],
};

const project: Project & {
  project_type: "website_development";
  custom_project_type: null;
} = {
  id: "project-1",
  owner_id: "user-1",
  title: "Website",
  description: "A website project",
  status: "draft",
  project_type: "website_development",
  custom_project_type: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const emptyState = {
  project_id: "project-1",
  version: 0,
  schema_version: 1 as const,
  facts: [],
  questions: [],
  conflicts: [],
  recommendations: [],
  decisions: [],
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getE2Project).mockResolvedValue(project);
  vi.mocked(listAnalysisRuns).mockResolvedValue([]);
  vi.mocked(getE2ProjectState).mockResolvedValue(emptyState);
  vi.mocked(listE2Conversations).mockResolvedValue([]);
  vi.mocked(listE2Messages).mockResolvedValue([]);
  vi.mocked(listE2Proposals).mockResolvedValue([]);
});

describe("AnalysisWorkspace", () => {
  it("renders the analysis response fields and source verification", () => {
    render(
      <MemoryRouter>
        <AnalysisWorkspace analysis={response} />
      </MemoryRouter>,
    );

    expect(screen.getByText(response.original_text)).toBeInTheDocument();
    expect(
      screen.getAllByText("Build a website with a contact page.").length,
    ).toBeGreaterThan(0);
    expect(screen.getByText("Source characters 0–42 (end exclusive)")).toBeInTheDocument();
    expect(screen.getByText("modern")).toBeInTheDocument();
    expect(screen.getByText("The visual style is subjective.")).toBeInTheDocument();
    expect(screen.getAllByText("Budget or budget range").length).toBeGreaterThan(0);
    expect(
      screen.getAllByText(/To be confirmed/).length,
    ).toBeGreaterThan(0);

    const questions = screen.getByRole("complementary", {
      name: "Analysis details",
    });
    expect(
      within(questions).getAllByText("What budget should we plan around?"),
    ).toHaveLength(2);
    expect(
      within(questions).getByText("View ready-to-send versions"),
    ).toBeInTheDocument();

    expect(screen.getByRole("heading", { name: "Draft brief" })).toBeInTheDocument();
    expect(screen.getByText(/Confirmed requirements:/)).toBeInTheDocument();
    expect(screen.getByText(/Assumptions and conflicts are not reported/)).toBeInTheDocument();
    expect(
      screen.getByText(/Their absence here does not mean none exist/),
    ).toBeInTheDocument();
  });

  it("explains unsupported suggestions instead of showing invented items", () => {
    render(
      <MemoryRouter>
        <AnalysisWorkspace analysis={response} />
      </MemoryRouter>,
    );

    expect(
      screen.getAllByText(/does not return suggestions or approval actions/i).length,
    ).toBeGreaterThan(0);
    expect(
      screen.queryByRole("button", { name: /accept|reject suggestion/i }),
    ).not.toBeInTheDocument();
  });

  it("shows the authenticated account and password management", () => {
    render(
      <MemoryRouter>
        <AccountSettingsPage />
      </MemoryRouter>,
    );

    expect(screen.getByText("person@example.com")).toBeInTheDocument();
    expect(
      screen.getByText(/Passwords and authentication credentials are not stored/),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Reset password" })).toHaveAttribute(
      "href",
      "/forgot-password",
    );
  });

  it("loads saved project history and offers analysis when the project is empty", async () => {
    render(
      <MemoryRouter initialEntries={["/projects/project-1"]}>
        <Routes>
          <Route element={<WorkspacePage />} path="/projects/:projectId" />
        </Routes>
      </MemoryRouter>,
    );

    expect(
      await screen.findByRole("heading", { name: "Website" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "No saved analysis yet" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Start an analysis" })).toHaveAttribute(
      "href",
      "/new?projectId=project-1",
    );
    await waitFor(() => {
      expect(getE2Project).toHaveBeenCalledWith("test-user-jwt", "user-1", "project-1");
      expect(listAnalysisRuns).toHaveBeenCalledWith("test-user-jwt", "user-1", "project-1");
    });
    expect(await screen.findByText("No canonical facts, questions, conflicts, recommendations, or decisions have been recorded yet."))
      .toBeInTheDocument();
    expect(await screen.findByText("No proposals are available to review. AI-generated proposals are not enabled by the current backend."))
      .toBeInTheDocument();
  });

  it("re-fetches persisted analysis history after remounting the project route", async () => {
    const savedRun: AnalysisRun = {
      id: "run-1",
      project_id: "project-1",
      original_text: response.original_text,
      preset: response.preset,
      result: response,
      created_at: "2026-01-02T10:00:00Z",
    };
    vi.mocked(listAnalysisRuns).mockResolvedValue([savedRun]);

    const page = render(
      <MemoryRouter initialEntries={["/projects/project-1"]}>
        <Routes>
          <Route element={<WorkspacePage />} path="/projects/:projectId" />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByText(response.original_text)).toBeInTheDocument();
    expect(
      screen.getByRole("combobox", { name: "Saved analysis" }),
    ).toHaveDisplayValue(/website/);
    page.unmount();

    render(
      <MemoryRouter initialEntries={["/projects/project-1"]}>
        <Routes>
          <Route element={<WorkspacePage />} path="/projects/:projectId" />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByText(response.original_text)).toBeInTheDocument();
    expect(getE2Project).toHaveBeenCalledTimes(2);
    expect(listAnalysisRuns).toHaveBeenCalledTimes(2);
  });

  it("does not invent a project when the owner-scoped API returns not found", async () => {
    vi.mocked(getE2Project).mockRejectedValue(new Error("Project not found."));
    vi.mocked(listAnalysisRuns).mockResolvedValue([]);

    render(
      <MemoryRouter initialEntries={["/projects/another-users-project"]}>
        <Routes>
          <Route element={<WorkspacePage />} path="/projects/:projectId" />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByRole("heading", { name: "Project unavailable" }))
      .toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Project not found.");
  });

  it("retries loading a project after a temporary request failure", async () => {
    const user = userEvent.setup();
    vi.mocked(getE2Project)
      .mockRejectedValueOnce(new Error("Project storage is unavailable."))
      .mockResolvedValueOnce(project);

    render(
      <MemoryRouter initialEntries={["/projects/project-1"]}>
        <Routes>
          <Route element={<WorkspacePage />} path="/projects/:projectId" />
        </Routes>
      </MemoryRouter>,
    );
    await user.click(
      await screen.findByRole("button", { name: "Retry loading project" }),
    );

    expect(await screen.findByRole("heading", { name: "Website" })).toBeInTheDocument();
    expect(getE2Project).toHaveBeenCalledTimes(2);
  });
});
