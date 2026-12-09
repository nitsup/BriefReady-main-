import { describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import {
  AnalysisSessionProvider,
  useAnalysisSession,
} from "../../app/AnalysisSession";
import { AnalysisPage } from "./AnalysisPage";
import { createAnalysisRun, listProjects } from "../../services/projects";
import type { AnalysisRun, Project } from "../../services/projects";
import type { AnalyzeResponse } from "../../types/analysis";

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
  project_type: "website_development",
  custom_project_type: null,
  status: "draft",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

function renderAnalysisPage() {
  return render(
    <MemoryRouter initialEntries={["/new?projectId=project-1"]}>
      <AnalysisSessionProvider>
        <AnalysisResultProbe />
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

function AnalysisResultProbe() {
  const { analysis } = useAnalysisSession();
  return (
    <span data-testid="analysis-result">
      {analysis?.original_text ?? "No analysis"}
    </span>
  );
}

function createDeferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((resolvePromise) => {
    resolve = resolvePromise;
  });
  return { promise, resolve };
}

function createAnalysisResult(originalText: string): AnalyzeResponse {
  return {
    original_text: originalText,
    preset: "general",
    confirmed: [],
    unclear: [],
    missing: [],
    draft_brief: { text: "", email_text: "", whatsapp_text: "" },
    deliverables_checklist: [],
    client_questions: [],
  };
}

function makeAnalysisRun(originalText: string): AnalysisRun {
  return {
    id: `run-${originalText}`,
    project_id: project.id,
    original_text: originalText,
    preset: "general",
    result: createAnalysisResult(originalText),
    created_at: "2026-01-01T00:00:00Z",
  };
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
    const retryButton = await screen.findByRole("button", {
      name: "Retry loading projects",
    });
    expect(
      screen.queryByText("Create a project before running a saved analysis."),
    ).not.toBeInTheDocument();
    await user.click(retryButton);

    expect(
      await screen.findByRole("combobox", { name: "Save analysis to" }),
    ).toBeInTheDocument();
    expect(listProjects).toHaveBeenCalledTimes(2);
  });

  it("ignores a late result after cancellation while a newer save is active", async () => {
    const user = userEvent.setup();
    const cancelledRun = createDeferred<AnalysisRun>();
    const currentRun = createDeferred<AnalysisRun>();
    const signals: AbortSignal[] = [];
    vi.mocked(listProjects).mockResolvedValue([project]);
    vi.mocked(createAnalysisRun).mockImplementation(
      (_token, _userId, _projectId, _request, signal) => {
        if (!signal) {
          throw new Error("The persisted analysis did not receive an abort signal.");
        }
        signals.push(signal);
        return signals.length === 1 ? cancelledRun.promise : currentRun.promise;
      },
    );

    renderAnalysisPage();
    await user.type(
      await screen.findByRole("textbox", { name: /describe your project/i }),
      "Create a site",
    );
    const submitButton = screen.getByRole("button", { name: /^Analyze brief$/ });
    await user.click(submitButton);
    await screen.findByText("Analyzing and saving your brief…");
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(signals[0].aborted).toBe(true);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The request was cancelled.",
    );
    await user.click(screen.getByRole("button", { name: "Analyze brief" }));
    expect(signals).toHaveLength(2);

    await act(async () => {
      cancelledRun.resolve(makeAnalysisRun("Stale result"));
      await cancelledRun.promise;
    });
    expect(screen.queryByText("Project route reached")).not.toBeInTheDocument();
    expect(screen.getByTestId("analysis-result")).toHaveTextContent("No analysis");

    await act(async () => {
      currentRun.resolve(makeAnalysisRun("Current result"));
      await currentRun.promise;
    });
    expect(screen.getByText("Project route reached")).toBeInTheDocument();
    expect(screen.getByTestId("analysis-result")).toHaveTextContent("Current result");
  });
});
