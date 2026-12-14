import { useEffect, useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ApiError } from "../../services/api";
import {
  getE2ProjectState,
  type ProjectState,
} from "../../services/e2";

interface CanonicalStatePanelProps {
  accessToken: string;
  userId: string;
  projectId: string;
  reloadKey: number;
  onVersionChange: (version: number | null) => void;
}

function getErrorMessage(error: unknown): string {
  return error instanceof ApiError || error instanceof Error
    ? error.message
    : "The canonical project state could not be loaded.";
}

export function CanonicalStatePanel({
  accessToken,
  userId,
  projectId,
  reloadKey,
  onVersionChange,
}: CanonicalStatePanelProps) {
  const [state, setState] = useState<ProjectState | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retryCount, setRetryCount] = useState(0);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setError(null);
    void getE2ProjectState(accessToken, userId, projectId)
      .then((result) => {
        if (active) {
          setState(result);
          onVersionChange(result.version);
        }
      })
      .catch((caughtError: unknown) => {
        if (active) {
          setError(getErrorMessage(caughtError));
          onVersionChange(null);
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
  }, [
    accessToken,
    onVersionChange,
    projectId,
    reloadKey,
    retryCount,
    userId,
  ]);

  const hasContent =
    state !== null &&
    (state.facts.length > 0 ||
      state.questions.length > 0 ||
      state.conflicts.length > 0 ||
      state.recommendations.length > 0 ||
      state.decisions.length > 0);

  return (
    <Card className="p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            E2 canonical state
          </p>
          <h2 className="mt-1 text-lg font-semibold text-slate-950">
            Project brief state
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            Confirmed facts, open questions, conflicts, recommendations, and
            approved decisions are shown as separate records.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {state && (
            <span className="text-sm font-medium text-slate-600">
              Version {state.version}
            </span>
          )}
          <Button
            disabled={isLoading}
            onClick={() => setRetryCount((count) => count + 1)}
            type="button"
            variant="secondary"
          >
            {isLoading ? "Refreshing…" : "Refresh state"}
          </Button>
        </div>
      </div>

      {error && (
        <div className="mt-5 rounded-lg border border-rose-200 bg-rose-50 p-4">
          <p className="text-sm text-rose-800" role="alert">
            {error}
          </p>
          {state && (
            <p className="mt-1 text-sm text-rose-800">
              Showing the last loaded state, which may be stale.
            </p>
          )}
          {!isLoading && (
            <Button
              className="mt-3"
              onClick={() => setRetryCount((count) => count + 1)}
              type="button"
              variant="secondary"
            >
              Retry state
            </Button>
          )}
        </div>
      )}

      {isLoading && !state ? (
        <p className="mt-5 text-sm text-slate-600" role="status">
          Loading canonical state…
        </p>
      ) : state && !hasContent ? (
        <p className="mt-5 rounded-lg bg-slate-50 px-4 py-3 text-sm text-slate-600">
          No canonical facts, questions, conflicts, recommendations, or
          decisions have been recorded yet.
        </p>
      ) : state ? (
        <div className="mt-5 grid gap-4 md:grid-cols-2">
          <StateList
            items={state.facts.map((fact) => ({
              id: fact.id,
              title: `${fact.category} · ${fact.field_key}`,
              detail: fact.detail,
              label: fact.epistemic_class.replaceAll("_", " "),
            }))}
            title="Facts"
          />
          <StateList
            items={state.questions.map((question) => ({
              id: question.id,
              title: question.question,
              detail: question.why_it_matters,
              label: `${question.status} · priority ${question.priority}`,
            }))}
            title="Open questions"
          />
          <StateList
            items={state.conflicts.map((conflict) => ({
              id: conflict.id,
              title: conflict.description,
              detail: conflict.resolution ?? "",
              label: conflict.status,
            }))}
            title="Conflicts"
          />
          <StateList
            items={state.recommendations.map((recommendation) => ({
              id: recommendation.id,
              title: recommendation.title,
              detail: `${recommendation.recommendation}\n\n${recommendation.rationale}`,
              label: `Recommendation · ${recommendation.status}`,
            }))}
            title="Recommendations (not requirements)"
          />
          <StateList
            items={state.decisions.map((decision) => ({
              id: decision.id,
              title: decision.choice,
              detail: decision.rationale ?? "",
              label: `Approved · state version ${decision.state_version}`,
            }))}
            title="Approved decisions"
          />
        </div>
      ) : null}
    </Card>
  );
}

interface StateListProps {
  title: string;
  items: Array<{
    id: string;
    title: string;
    detail: string;
    label: string;
  }>;
}

function StateList({ title, items }: StateListProps) {
  if (items.length === 0) {
    return null;
  }

  return (
    <section aria-label={title} className="rounded-lg border border-slate-200 p-4">
      <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
      <ul className="mt-3 space-y-3">
        {items.map((item) => (
          <li className="border-t border-slate-100 pt-3 first:border-0 first:pt-0" key={item.id}>
            <p className="text-sm font-medium text-slate-800">{item.title}</p>
            <p className="mt-1 whitespace-pre-wrap text-sm leading-5 text-slate-600">
              {item.detail}
            </p>
            <p className="mt-1 text-xs capitalize text-slate-500">{item.label}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
