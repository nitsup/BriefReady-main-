import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { CanonicalStatePanel } from "./CanonicalStatePanel";
import { getE2ProjectState } from "../../services/e2";

vi.mock("../../services/e2", () => ({
  getE2ProjectState: vi.fn(),
}));

const state = {
  project_id: "project-1",
  version: 2,
  schema_version: 1 as const,
  facts: [
    {
      id: "fact-1",
      category: "Scope",
      field_key: "contact_page",
      detail: "The site needs a contact page.",
      epistemic_class: "user_stated",
      status: "current",
    },
  ],
  questions: [],
  conflicts: [],
  recommendations: [],
  decisions: [],
};

function renderPanel(onVersionChange = vi.fn()) {
  return render(
    <CanonicalStatePanel
      accessToken="user-jwt"
      onVersionChange={onVersionChange}
      projectId="project-1"
      reloadKey={0}
      userId="user-1"
    />,
  );
}

describe("CanonicalStatePanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getE2ProjectState).mockResolvedValue(state);
  });

  it("shows canonical facts and passes the retrieved state version to the workspace", async () => {
    const onVersionChange = vi.fn();
    renderPanel(onVersionChange);

    expect(await screen.findByText("The site needs a contact page."))
      .toBeInTheDocument();
    expect(screen.getByText("Version 2")).toBeInTheDocument();
    expect(onVersionChange).toHaveBeenCalledWith(2);
  });

  it("shows a real state error and retries the request", async () => {
    const user = userEvent.setup();
    vi.mocked(getE2ProjectState)
      .mockRejectedValueOnce(new Error("State service unavailable."))
      .mockResolvedValueOnce(state);
    renderPanel();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "State service unavailable.",
    );
    await user.click(screen.getByRole("button", { name: "Retry state" }));
    expect(await screen.findByText("The site needs a contact page."))
      .toBeInTheDocument();
    expect(getE2ProjectState).toHaveBeenCalledTimes(2);
  });
});
