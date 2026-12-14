import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ProposalReviewPanel } from "./ProposalReviewPanel";
import {
  decideE2Proposal,
  listE2Proposals,
} from "../../services/e2";

vi.mock("../../services/e2", () => ({
  decideE2Proposal: vi.fn(),
  listE2Proposals: vi.fn(),
}));

const pendingProposal = {
  proposal: {
    proposal_id: "proposal-1",
    base_state_version: 2,
    author_type: "user" as const,
    proposal_digest: `sha256:${"a".repeat(64)}`,
    operations: [{ operation: "add_fact", detail: "Include a contact page." }],
  },
  status: "pending" as const,
};

const updatedState = {
  project_id: "project-1",
  version: 3,
  schema_version: 1 as const,
  facts: [],
  questions: [],
  conflicts: [],
  recommendations: [],
  decisions: [],
};

describe("ProposalReviewPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listE2Proposals).mockResolvedValue([pendingProposal]);
    vi.mocked(decideE2Proposal).mockResolvedValue({
      decision: {
        proposal_id: "proposal-1",
        decision: "approve",
        expected_state_version: 2,
        proposal_digest: pendingProposal.proposal.proposal_digest,
        rationale: null,
      },
      state: updatedState,
    });
  });

  it("binds approval to the current state version and exact proposal digest", async () => {
    const user = userEvent.setup();
    const onStateChanged = vi.fn();
    vi.mocked(listE2Proposals)
      .mockResolvedValueOnce([pendingProposal])
      .mockResolvedValueOnce([{ ...pendingProposal, status: "approved" }]);
    render(
      <ProposalReviewPanel
        accessToken="user-jwt"
        onStateChanged={onStateChanged}
        projectId="project-1"
        stateVersion={2}
        userId="user-1"
      />,
    );

    await user.click(
      await screen.findByRole("button", { name: "Approve proposal" }),
    );

    expect(decideE2Proposal).toHaveBeenCalledWith(
      "user-jwt",
      "user-1",
      "project-1",
      "proposal-1",
      "approve",
      2,
      pendingProposal.proposal.proposal_digest,
    );
    expect(onStateChanged).toHaveBeenCalledOnce();
  });

  it("does not offer a decision when the current state version is unavailable", async () => {
    render(
      <ProposalReviewPanel
        accessToken="user-jwt"
        onStateChanged={vi.fn()}
        projectId="project-1"
        stateVersion={null}
        userId="user-1"
      />,
    );

    expect(await screen.findByRole("button", { name: "Approve proposal" }))
      .toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Decisions are unavailable until the current canonical state is loaded.",
    );
  });

  it("does not expose approval for a non-user-authored proposal", async () => {
    vi.mocked(listE2Proposals).mockResolvedValue([
      {
        ...pendingProposal,
        proposal: { ...pendingProposal.proposal, author_type: "model" },
      },
    ]);
    render(
      <ProposalReviewPanel
        accessToken="user-jwt"
        onStateChanged={vi.fn()}
        projectId="project-1"
        stateVersion={2}
        userId="user-1"
      />,
    );

    expect(await screen.findByText(
      "This proposal is not available for approval through the user-authored proposal route.",
    )).toHaveAttribute("role", "status");
    expect(
      screen.queryByRole("button", { name: "Approve proposal" }),
    ).not.toBeInTheDocument();
  });
});
