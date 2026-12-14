import { useEffect, useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ApiError } from "../../services/api";
import {
  decideE2Proposal,
  listE2Proposals,
  type E2Proposal,
} from "../../services/e2";

interface ProposalReviewPanelProps {
  accessToken: string;
  userId: string;
  projectId: string;
  stateVersion: number | null;
  onStateChanged: () => void;
}

function getErrorMessage(error: unknown): string {
  return error instanceof ApiError || error instanceof Error
    ? error.message
    : "Proposals could not be loaded.";
}

export function ProposalReviewPanel({
  accessToken,
  userId,
  projectId,
  stateVersion,
  onStateChanged,
}: ProposalReviewPanelProps) {
  const [proposals, setProposals] = useState<E2Proposal[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [pendingDecisionId, setPendingDecisionId] = useState<string | null>(null);
  const [reloadCount, setReloadCount] = useState(0);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setError(null);
    void listE2Proposals(accessToken, userId, projectId)
      .then((items) => {
        if (active) {
          setProposals(items);
        }
      })
      .catch((caughtError: unknown) => {
        if (active) {
          setError(getErrorMessage(caughtError));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken, projectId, reloadCount, userId]);

  async function submitDecision(proposal: E2Proposal, decision: "approve" | "reject") {
    if (stateVersion === null) {
      setDecisionError("Load the current project state before reviewing a proposal.");
      return;
    }

    setPendingDecisionId(proposal.proposal.proposal_id);
    setDecisionError(null);
    try {
      await decideE2Proposal(
        accessToken,
        userId,
        projectId,
        proposal.proposal.proposal_id,
        decision,
        stateVersion,
        proposal.proposal.proposal_digest,
      );
      onStateChanged();
      setReloadCount((count) => count + 1);
    } catch (caughtError) {
      setDecisionError(getErrorMessage(caughtError));
    } finally {
      setPendingDecisionId(null);
    }
  }

  return (
    <Card className="p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Review required
          </p>
          <h2 className="mt-1 text-lg font-semibold text-slate-950">
            Project proposals
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            Approvals are bound to the proposal digest and current state version.
            A proposal does not become confirmed until the backend accepts your
            decision.
          </p>
        </div>
        <Button
          disabled={isLoading}
          onClick={() => setReloadCount((count) => count + 1)}
          type="button"
          variant="secondary"
        >
          {isLoading ? "Refreshing…" : "Refresh proposals"}
        </Button>
      </div>

      {error && (
        <p className="mt-5 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800" role="alert">
          {error}
        </p>
      )}
      {decisionError && (
        <div className="mt-5 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3">
          <p className="text-sm text-rose-800" role="alert">
            {decisionError}
          </p>
          <Button
            className="mt-3"
            onClick={() => {
              setDecisionError(null);
              onStateChanged();
              setReloadCount((count) => count + 1);
            }}
            type="button"
            variant="secondary"
          >
            Reload state and proposals
          </Button>
        </div>
      )}
      {stateVersion === null && (
        <p className="mt-4 text-sm text-amber-800" role="status">
          Decisions are unavailable until the current canonical state is loaded.
        </p>
      )}

      {isLoading && proposals.length === 0 ? (
        <p className="mt-5 text-sm text-slate-600" role="status">
          Loading proposals…
        </p>
      ) : proposals.length === 0 && !error ? (
        <p className="mt-5 rounded-lg bg-slate-50 px-4 py-3 text-sm leading-6 text-slate-600">
          No proposals are available to review. AI-generated proposals are not
          enabled by the current backend.
        </p>
      ) : (
        <ul className="mt-5 space-y-4">
          {proposals.map((item) => {
            const proposal = item.proposal;
            const isBusy = pendingDecisionId === proposal.proposal_id;
            return (
              <li
                className="rounded-lg border border-slate-200 p-4"
                key={proposal.proposal_id}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-semibold text-slate-900">
                    Proposal · state version {proposal.base_state_version}
                  </p>
                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs capitalize text-slate-700">
                    {item.status}
                  </span>
                </div>
                <p className="mt-1 text-xs capitalize text-slate-500">
                  Authored by {proposal.author_type.replaceAll("_", " ")}
                </p>
                <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-slate-700">
                  {proposal.operations.map((operation, index) => (
                    <li key={`${proposal.proposal_id}-${index}`}>
                      {describeOperation(operation)}
                    </li>
                  ))}
                </ul>
                {item.status === "pending" &&
                  proposal.author_type !== "user" && (
                    <p className="mt-4 text-sm text-amber-800" role="status">
                      This proposal is not available for approval through the
                      user-authored proposal route.
                    </p>
                  )}
                {item.status === "pending" &&
                  proposal.author_type === "user" && (
                    <div className="mt-4 flex flex-wrap gap-2">
                      <Button
                        disabled={
                          stateVersion === null || pendingDecisionId !== null
                        }
                        onClick={() => void submitDecision(item, "approve")}
                        type="button"
                      >
                        {isBusy ? "Submitting…" : "Approve proposal"}
                      </Button>
                      <Button
                        disabled={
                          stateVersion === null || pendingDecisionId !== null
                        }
                        onClick={() => void submitDecision(item, "reject")}
                        type="button"
                        variant="secondary"
                      >
                        Reject
                      </Button>
                    </div>
                  )}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

function describeOperation(operation: Record<string, unknown>): string {
  const operationType =
    typeof operation.operation === "string"
      ? operation.operation.replaceAll("_", " ")
      : "State change";
  const detail =
    typeof operation.detail === "string"
      ? operation.detail
      : typeof operation.question === "string"
        ? operation.question
        : typeof operation.description === "string"
          ? operation.description
          : typeof operation.title === "string"
            ? operation.title
            : "";
  return detail ? `${operationType}: ${detail}` : operationType;
}
