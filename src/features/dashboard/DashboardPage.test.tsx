import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  MemoryRouter,
  Route,
  Routes,
  useNavigate,
} from "react-router-dom";
import { DashboardPage } from "./DashboardPage";
import {
  deleteProject,
  updateProject,
  type Project,
} from "../../services/projects";
import {
  createE2Project,
  createE2RequestId,
  listE2Projects,
} from "../../services/e2";

vi.mock("../../app/AuthSession", () => ({
  useAuthSession: () => ({
    session: {
      access_token: "current-user-jwt",
      user: { id: "user-1" },
    },
  }),
}));

vi.mock("../../services/projects", () => ({
  deleteProject: vi.fn(),
  updateProject: vi.fn(),
}));

vi.mock("../../services/e2", () => ({
  createE2Project: vi.fn(),
  createE2RequestId: vi.fn(),
  listE2Projects: vi.fn(),
}));

const project: Project & {
  project_type: "website_development";
  custom_project_type: null;
} = {
  id: "project-1",
  owner_id: "user-1",
  title: "Website",
  description: "A project site",
  status: "draft",
  project_type: "website_development",
  custom_project_type: null,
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
    vi.clearAllMocks();
    vi.mocked(listE2Projects).mockResolvedValue([project]);
    vi.mocked(createE2Project).mockResolvedValue(project);
    vi.mocked(createE2RequestId).mockReturnValue("request-1");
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
    vi.mocked(listE2Projects)
      .mockResolvedValueOnce([])
      .mockResolvedValue([project]);
    renderDashboard();

    expect(await screen.findByRole("heading", { name: "Start with your first project" }))
      .toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Create project" }));
    fireEvent.change(screen.getByLabelText(/Project name/), {
      target: { value: "Website" },
    });
    fireEvent.change(screen.getByLabelText("Description"), {
      target: { value: "A project site" },
    });
    await user.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Create project",
      }),
    );

    expect(createE2Project).toHaveBeenCalled();
    expect(await screen.findByRole("button", { name: "Return to dashboard" }))
      .toBeInTheDocument();
    expect(createE2Project).toHaveBeenCalledWith(
      "current-user-jwt",
      "user-1",
      {
        title: "Website",
        description: "A project site",
        status: "draft",
      },
      "request-1",
    );

    await user.click(screen.getByRole("button", { name: "Return to dashboard" }));
    expect(await screen.findByRole("link", { name: "Website" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Edit" }));
    const titleInput = screen.getByLabelText(/Project name/);
    fireEvent.change(titleInput, { target: { value: "Updated website" } });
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
    vi.mocked(listE2Projects).mockRejectedValue(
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
    vi.mocked(listE2Projects)
      .mockRejectedValueOnce(new Error("Project storage is unavailable."))
      .mockResolvedValueOnce([project]);
    renderDashboard();

    await user.click(
      await screen.findByRole("button", { name: "Retry loading projects" }),
    );

    expect(await screen.findByRole("link", { name: "Website" })).toBeInTheDocument();
    expect(listE2Projects).toHaveBeenCalledTimes(2);
  });

  it("reuses the project request ID when retrying the same create request", async () => {
    const user = userEvent.setup();
    vi.mocked(createE2Project)
      .mockRejectedValueOnce(new Error("The request timed out."))
      .mockResolvedValueOnce(project);
    vi.mocked(listE2Projects).mockResolvedValue([]);
    renderDashboard();

    await user.click(screen.getByRole("button", { name: "New project" }));
    fireEvent.change(screen.getByLabelText(/Project name/), {
      target: { value: "Website" },
    });
    await user.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Create project",
      }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The request timed out.",
    );

    await user.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Create project",
      }),
    );

    expect(await screen.findByRole("button", { name: "Return to dashboard" }))
      .toBeInTheDocument();
    expect(createE2Project).toHaveBeenNthCalledWith(
      1,
      "current-user-jwt",
      "user-1",
      { title: "Website", description: "", status: "draft" },
      "request-1",
    );
    expect(createE2Project).toHaveBeenNthCalledWith(
      2,
      "current-user-jwt",
      "user-1",
      { title: "Website", description: "", status: "draft" },
      "request-1",
    );
  });
});
