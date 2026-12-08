import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { DashboardPage } from "./DashboardPage";
import {
  createProject,
  deleteProject,
  listProjects,
  updateProject,
  type Project,
} from "../../services/projects";

vi.mock("../../app/AuthSession", () => ({
  useAuthSession: () => ({
    session: {
      access_token: "current-user-jwt",
      user: { id: "user-1" },
    },
  }),
}));

vi.mock("../../services/projects", () => ({
  createProject: vi.fn(),
  deleteProject: vi.fn(),
  listProjects: vi.fn(),
  updateProject: vi.fn(),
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

function ProjectRoute() {
  const navigate = useNavigate();
  return (
    <button onClick={() => navigate("/")} type="button">
      Return to dashboard
    </button>
  );
}

function renderDashboard() {
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <Routes>
        <Route element={<DashboardPage />} path="/" />
        <Route element={<ProjectRoute />} path="/projects/:projectId" />
      </Routes>
    </MemoryRouter>,
  );
}

describe("DashboardPage project persistence", () => {
  beforeEach(() => {
    vi.mocked(listProjects).mockResolvedValue([]);
    vi.mocked(createProject).mockResolvedValue(project);
    vi.mocked(updateProject).mockResolvedValue({
      ...project,
      title: "Updated website",
    });
    vi.mocked(deleteProject).mockResolvedValue();

    Object.defineProperty(HTMLDialogElement.prototype, "showModal", {
      configurable: true,
      value(this: HTMLDialogElement) {
        this.open = true;
      },
    });
    Object.defineProperty(HTMLDialogElement.prototype, "close", {
      configurable: true,
      value(this: HTMLDialogElement) {
        this.open = false;
        this.dispatchEvent(new Event("close"));
      },
    });
  });

  it("creates, reloads, edits, and deletes projects through authenticated API calls", async () => {
    const user = userEvent.setup();
    vi.mocked(listProjects)
      .mockResolvedValueOnce([])
      .mockResolvedValue([project]);
    renderDashboard();

    expect(await screen.findByRole("heading", { name: "Start with your first project" }))
      .toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Create project" }));
    await user.type(screen.getByLabelText(/Project name/), "Website");
    await user.type(screen.getByLabelText("Description"), "A project site");
    await user.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Create project",
      }),
    );

    expect(await screen.findByRole("button", { name: "Return to dashboard" }))
      .toBeInTheDocument();
    expect(createProject).toHaveBeenCalledWith("current-user-jwt", "user-1", {
      title: "Website",
      description: "A project site",
      status: "draft",
    });

    await user.click(screen.getByRole("button", { name: "Return to dashboard" }));
    expect(await screen.findByRole("link", { name: "Website" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Edit" }));
    const titleInput = screen.getByLabelText(/Project name/);
    await user.clear(titleInput);
    await user.type(titleInput, "Updated website");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("link", { name: "Updated website" }))
      .toBeInTheDocument();
    expect(updateProject).toHaveBeenCalledWith("current-user-jwt", "user-1", project.id, {
      title: "Updated website",
      description: project.description,
      status: project.status,
    });

    await user.click(screen.getByRole("button", { name: "Delete project" }));
    await user.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Delete project",
      }),
    );
    expect(await screen.findByRole("heading", { name: "Start with your first project" }))
      .toBeInTheDocument();
    expect(deleteProject).toHaveBeenCalledWith("current-user-jwt", "user-1", project.id);
  }, 15_000);

  it("shows a real API failure instead of presenting empty storage as success", async () => {
    vi.mocked(listProjects).mockRejectedValue(
      new Error("Project storage is unavailable."),
    );
    renderDashboard();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Project storage is unavailable.",
    );
    expect(
      screen.queryByRole("heading", { name: "Start with your first project" }),
    ).not.toBeInTheDocument();
  });

  it("retries a failed project list and shows the restored result", async () => {
    const user = userEvent.setup();
    vi.mocked(listProjects)
      .mockRejectedValueOnce(new Error("Project storage is unavailable."))
      .mockResolvedValueOnce([project]);
    renderDashboard();

    await user.click(
      await screen.findByRole("button", { name: "Retry loading projects" }),
    );

    expect(await screen.findByRole("link", { name: "Website" })).toBeInTheDocument();
    expect(listProjects).toHaveBeenCalledTimes(2);
  });
});
