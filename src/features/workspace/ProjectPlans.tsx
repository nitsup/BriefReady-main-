import { useEffect, useRef, useState } from "react";
import {
  createProjectPlan,
  getProjectPlan,
  listProjectPlans,
  type ProjectPlan,
} from "../../services/plans";
import type { Conversation } from "../../services/conversations";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { inputStyles } from "../../components/ui/FormField";

interface ProjectPlansProps {
  accessToken: string;
  userId: string;
  projectId: string;
  conversation: Conversation | null;
}

export function ProjectPlans({
  accessToken,
  userId,
  projectId,
  conversation,
}: ProjectPlansProps) {
  const [plans, setPlans] = useState<ProjectPlan[]>([]);
  const [selectedPlanId, setSelectedPlanId] = useState("");
  const [selectedPlan, setSelectedPlan] = useState<ProjectPlan | null>(null);
  const [isLoadingHistory, setIsLoadingHistory] = useState(true);
  const [isLoadingPlan, setIsLoadingPlan] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadCounter, setReloadCounter] = useState(0);
  const selectedConversationIdRef = useRef(conversation?.id ?? null);
  selectedConversationIdRef.current = conversation?.id ?? null;

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setPlans([]);
    setSelectedPlanId("");
    setSelectedPlan(null);
    setError(null);
    setIsLoadingHistory(true);
    void listProjectPlans(accessToken, userId, projectId, controller.signal)
      .then((records) => {
        if (!active) {
          return;
        }
        const ordered = [...records].sort(
          (left, right) =>
            new Date(right.created_at).getTime() -
            new Date(left.created_at).getTime(),
        );
        setPlans(ordered);
        setSelectedPlanId(ordered[0]?.id ?? "");
      })
      .catch((caught: unknown) => {
        if (active && !isAbortError(caught)) {
          setError(errorMessage(caught, "Plan history could not be loaded."));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingHistory(false);
        }
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [accessToken, userId, projectId, reloadCounter]);

  useEffect(() => {
    if (!selectedPlanId) {
      setSelectedPlan(null);
      setIsLoadingPlan(false);
      return;
    }
    const controller = new AbortController();
    let active = true;
    setSelectedPlan(null);
    setError(null);
    setIsLoadingPlan(true);
    void getProjectPlan(
      accessToken,
      userId,
      projectId,
      selectedPlanId,
      controller.signal,
    )
      .then((record) => {
        if (active) {
          setSelectedPlan(record);
        }
      })
      .catch((caught: unknown) => {
        if (active && !isAbortError(caught)) {
          setError(errorMessage(caught, "The selected plan could not be loaded."));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingPlan(false);
        }
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [accessToken, userId, projectId, selectedPlanId]);

  async function handleGenerate() {
    if (
      !conversation ||
      conversation.status !== "active" ||
      conversation.state.readiness === "needs_discovery" ||
      isGenerating
    ) {
      return;
    }
    const requestId = globalThis.crypto?.randomUUID?.();
    if (!requestId) {
      setError("A secure request ID could not be generated. Reload and try again.");
      return;
    }
    setIsGenerating(true);
    setError(null);
    try {
      const plan = await createProjectPlan(
        accessToken,
        userId,
        projectId,
        {
          conversation_id: conversation.id,
          expected_conversation_version: conversation.version,
          client_request_id: requestId,
          allow_provisional:
            conversation.state.readiness === "provisional_ready",
        },
      );
      setPlans((current) =>
        [plan, ...current.filter((item) => item.id !== plan.id)].sort(
          (left, right) =>
            new Date(right.created_at).getTime() -
            new Date(left.created_at).getTime(),
        ),
      );
      if (selectedConversationIdRef.current === conversation.id) {
        setSelectedPlanId(plan.id);
        setSelectedPlan(plan);
      }
    } catch (caught) {
      setError(errorMessage(caught, "A plan could not be generated."));
    } finally {
      setIsGenerating(false);
    }
  }

  const readiness = conversation?.state.readiness;
  const canGenerate =
    !isLoadingHistory &&
    conversation?.status === "active" &&
    (readiness === "provisional_ready" || readiness === "ready");

  return (
    <section aria-labelledby="project-plans-title" className="mt-5">
      <Card className="p-4 sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h2
              className="text-xl font-semibold tracking-tight text-slate-950"
              id="project-plans-title"
            >
              Project plans
            </h2>
            <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-600">
              Plans are separate from confirmed project facts. Review the
              readiness label and generated recommendations before adopting them.
            </p>
          </div>
          <Button
            disabled={!canGenerate || isGenerating}
            onClick={() => void handleGenerate()}
            type="button"
          >
            {isGenerating
              ? "Submitting plan request…"
              : readiness === "provisional_ready"
                ? "Generate provisional plan"
                : readiness === "ready"
                  ? "Generate plan for review"
                  : "Continue discovery first"}
          </Button>
        </div>

        {error && (
          <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-3">
            <p className="text-sm text-rose-900" role="alert">
              {error}
            </p>
            {!plans.length && (
              <Button
                className="mt-3"
                onClick={() => setReloadCounter((count) => count + 1)}
                type="button"
                variant="secondary"
              >
                Reload plan history
              </Button>
            )}
          </div>
        )}

        {isLoadingHistory ? (
          <p className="mt-5 text-sm text-slate-600" role="status">
            Loading plan history…
          </p>
        ) : plans.length === 0 && !error ? (
          <p className="mt-5 rounded-lg bg-slate-50 p-4 text-sm leading-6 text-slate-600">
            No plans have been generated for this project.
          </p>
        ) : plans.length > 0 ? (
          <div className="mt-5">
            <label
              className="mb-2 block text-sm font-semibold text-slate-800"
              htmlFor="plan-history"
            >
              Plan history
            </label>
            <select
              className={`${inputStyles} max-w-2xl`}
              id="plan-history"
              onChange={(event) => setSelectedPlanId(event.currentTarget.value)}
              value={selectedPlanId}
            >
              {plans.map((plan) => (
                <option key={plan.id} value={plan.id}>
                  Revision {plan.revision} · {plan.status.replaceAll("_", " ")} ·{" "}
                  {formatTimestamp(plan.created_at)}
                </option>
              ))}
            </select>
          </div>
        ) : null}

        {isLoadingPlan && (
          <p className="mt-5 text-sm text-slate-600" role="status">
            Loading selected plan…
          </p>
        )}
        {selectedPlan && <PlanDetails plan={selectedPlan} />}
      </Card>
    </section>
  );
}

function PlanDetails({ plan }: { plan: ProjectPlan }) {
  return (
    <article aria-label={`Plan revision ${plan.revision}`} className="mt-5 space-y-5">
      <header className="border-b border-slate-200 pb-4">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
              plan.status === "provisional"
                ? "bg-amber-100 text-amber-900"
                : "bg-emerald-100 text-emerald-900"
            }`}
          >
            {plan.status === "provisional" ? "Provisional" : "Ready for review"}
          </span>
          <span className="text-xs text-slate-500">
            Revision {plan.revision} · {plan.format.replaceAll("_", " ")}
          </span>
        </div>
        <h3 className="mt-3 text-lg font-semibold text-slate-950">{plan.title}</h3>
        <p className="mt-2 text-sm leading-6 text-slate-700">{plan.objective}</p>
      </header>

      <div className="grid gap-4 md:grid-cols-2">
        <section>
          <h4 className="text-sm font-semibold text-slate-900">Recommendation</h4>
          <p className="mt-1 text-sm leading-6 text-slate-700">
            {plan.recommendation}
          </p>
        </section>
        <section>
          <h4 className="text-sm font-semibold text-slate-900">Rationale</h4>
          <p className="mt-1 text-sm leading-6 text-slate-700">{plan.rationale}</p>
        </section>
      </div>

      {plan.elements.length > 0 && (
        <section>
          <h4 className="text-sm font-semibold text-slate-900">
            Relevant elements
          </h4>
          <ul className="mt-2 grid gap-2 sm:grid-cols-2">
            {plan.elements.map((element, index) => (
              <li className="rounded-lg bg-slate-50 p-3" key={`${element.title}-${index}`}>
                <p className="text-sm font-medium text-slate-900">
                  {element.title}
                </p>
                <p className="mt-1 text-sm leading-5 text-slate-600">
                  {element.detail}
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}

      {plan.sections.length > 0 && (
        <div className="space-y-4">
          {plan.sections.map((section, index) => (
            <section key={`${section.title}-${index}`}>
              <h4 className="text-sm font-semibold text-slate-900">
                {section.title}
              </h4>
              <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-slate-700">
                {section.content}
              </p>
            </section>
          ))}
        </div>
      )}

      {plan.milestones.length > 0 && (
        <section>
          <h4 className="text-sm font-semibold text-slate-900">Milestones</h4>
          <ol className="mt-2 space-y-3">
            {plan.milestones.map((milestone, milestoneIndex) => (
              <li
                className="rounded-lg border border-slate-200 p-3"
                key={`${milestone.title}-${milestoneIndex}`}
              >
                <h5 className="text-sm font-semibold text-slate-900">
                  {milestoneIndex + 1}. {milestone.title}
                </h5>
                {milestone.description && (
                  <p className="mt-1 text-sm text-slate-600">
                    {milestone.description}
                  </p>
                )}
                {milestone.tasks.length > 0 && (
                  <ul className="mt-3 space-y-3">
                    {milestone.tasks.map((task, taskIndex) => (
                      <li
                        className="border-l-2 border-sky-200 pl-3"
                        key={`${task.title}-${taskIndex}`}
                      >
                        <p className="text-sm font-medium text-slate-800">
                          {task.title}
                          {task.estimate && (
                            <span className="ml-2 text-xs font-normal text-slate-500">
                              Estimate: {task.estimate}
                            </span>
                          )}
                        </p>
                        {task.description && (
                          <p className="mt-1 text-sm text-slate-600">
                            {task.description}
                          </p>
                        )}
                        {task.acceptance_criteria.length > 0 && (
                          <ul className="mt-1 list-disc pl-5 text-xs leading-5 text-slate-600">
                            {task.acceptance_criteria.map((criterion, index) => (
                              <li key={`${criterion}-${index}`}>{criterion}</li>
                            ))}
                          </ul>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ol>
        </section>
      )}

      {(plan.provider_metadata ?? plan.provider) && (
        <details className="rounded-lg border border-slate-200 px-3 py-2">
          <summary className="cursor-pointer text-xs font-semibold text-slate-600">
            Provider metadata
          </summary>
          {plan.provider && (
            <p className="mt-2 text-xs text-slate-700">
              Provider: {plan.provider}
            </p>
          )}
          <dl className="mt-2 grid gap-2 text-xs sm:grid-cols-2">
            {Object.entries(plan.provider_metadata ?? {}).map(
              ([key, value]) => (
                <div key={key}>
                  <dt className="font-semibold capitalize text-slate-500">
                    {key.replaceAll("_", " ")}
                  </dt>
                  <dd className="mt-0.5 break-words text-slate-700">
                    {typeof value === "string" ||
                    typeof value === "number" ||
                    typeof value === "boolean"
                      ? String(value)
                      : value === null
                        ? "—"
                        : JSON.stringify(value)}
                  </dd>
                </div>
              ),
            )}
          </dl>
        </details>
      )}
    </article>
  );
}

function formatTimestamp(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}
