import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AnalysisSessionProvider } from "../../app/AnalysisSession";
import { AnalysisPage } from "./AnalysisPage";
import { createAnalysisRun, listProjects } from "../../services/projects";
import type { Project } from "../../services/projects";

vi.mock("../../app/AuthSession", () => ({
  useAuthSession: () => ({
    session: {
      access_token: "test-user-jwt",
      user: { id: "user-1" },
    },
  }),
}));

vi.mock("../../services/projects", () => ({
  createAnalysisRun: vi.fn(),
  listProjects: vi.fn(),
}));

const project: Project = {
  id: "project-1",
  owner_id: "user-1",
  title: "Website",
  description: "A project site",
  status: "draft",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

function renderAnalysisPage() {
  return render(
    <MemoryRouter initialEntries={["/new?projectId=project-1"]}>
      <AnalysisSessionProvider>
        <Routes>
          <Route element={<AnalysisPage />} path="/new" />
          <Route
            element={<p>Project route reached</p>}
            path="/projects/:projectId"
          />
        </Routes>
      </AnalysisSessionProvider>
    </MemoryRouter>,
  );
}

describe("AnalysisPage request lifecycle", () => {
  it("aborts an in-flight persisted analysis when the user cancels", async () => {
    const user = userEvent.setup();
    let requestSignal: AbortSignal | undefined;
    vi.mocked(listProjects).mockResolvedValue([project]);
    vi.mocked(createAnalysisRun).mockImplementation(
      (_token, _userId, _projectId, _request, signal) =>
        new Promise((_resolve, reject) => {
          requestSignal = signal;
          signal?.addEventListener(
            "abort",
            () => reject(new DOMException("Aborted", "AbortError")),
            { once: true },
          );
        }),
    );

    renderAnalysisPage();
    await user.type(
      await screen.findByRole("textbox", { name: /describe your project/i }),
      "Create a site",
    );
    await user.click(screen.getByRole("button", { name: /^Analyze brief$/ }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Analyzing and saving your brief…",
    );
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(requestSignal?.aborted).toBe(true);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The request was cancelled.",
    );
    expect(screen.getByRole("button", { name: "Analyze brief" })).toBeEnabled();
  });

  it("saves the original text to the selected project and opens that project", async () => {
    const user = userEvent.setup();
    vi.mocked(listProjects).mockResolvedValue([project]);
    vi.mocked(createAnalysisRun).mockResolvedValue({
      id: "run-1",
      project_id: project.id,
      original_text: "  Build a website  ",
      preset: "website",
      result: {
        original_text: "  Build a website  ",
        preset: "website",
        confirmed: [],
        unclear: [],
        missing: [],
        draft_brief: { text: "", email_text: "", whatsapp_text: "" },
        deliverables_checklist: [],
        client_questions: [],
      },
      created_at: "2026-01-01T00:00:00Z",
    });

    renderAnalysisPage();
    await user.type(
      await screen.findByRole("textbox", { name: /describe your project/i }),
      "  Build a website  ",
    );
    await user.selectOptions(
      screen.getByRole("combobox", { name: "Save analysis to" }),
      project.id,
    );
    await user.click(screen.getByRole("button", { name: /^Analyze brief$/ }));

    expect(await screen.findByText("Project route reached")).toBeInTheDocument();
    expect(createAnalysisRun).toHaveBeenCalledWith(
      "test-user-jwt",
      "user-1",
      project.id,
      { original_text: "  Build a website  ", preset: "general" },
      expect.any(AbortSignal),
    );
  });

  it("renders a rejected API request as an accessible error", async () => {
    const user = userEvent.setup();
    vi.mocked(listProjects).mockResolvedValue([project]);
    vi.mocked(createAnalysisRun).mockRejectedValue(
      new Error("The API address is not configured."),
    );

    renderAnalysisPage();
    await user.type(
      await screen.findByRole("textbox", { name: /describe your project/i }),
      "Create a site",
    );
    await user.click(screen.getByRole("button", { name: /^Analyze brief$/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The API address is not configured.",
    );
    expect(screen.queryByText("Project route reached")).not.toBeInTheDocument();
  });

  it("retries loading projects after a temporary API failure", async () => {
    const user = userEvent.setup();
    vi.mocked(listProjects)
      .mockRejectedValueOnce(new Error("Project storage is unavailable."))
      .mockResolvedValueOnce([project]);

    renderAnalysisPage();
    await user.click(
      await screen.findByRole("button", { name: "Retry loading projects" }),
    );

    expect(
      await screen.findByRole("combobox", { name: "Save analysis to" }),
    ).toBeInTheDocument();
    expect(listProjects).toHaveBeenCalledTimes(2);
  });
});
