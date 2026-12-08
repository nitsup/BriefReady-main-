import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useAuthSession } from "../../app/AuthSession";
import { useAnalysisSession } from "../../app/AnalysisSession";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Dialog } from "../../components/ui/Dialog";
import { FormField, inputStyles } from "../../components/ui/FormField";
import { Icon } from "../../components/ui/Icon";
import { AnalysisForm } from "./AnalysisForm";
import { ApiError } from "../../services/api";
import {
  createAnalysisRun,
  listProjects,
  type Project,
} from "../../services/projects";
import type { Preset } from "../../types/analysis";

function getErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  if (error instanceof Error && error.name === "AbortError") {
    return "Analysis was cancelled.";
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "The analysis could not be completed. Please try again.";
}

export function AnalysisPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { session } = useAuthSession();
  const { setAnalysis } = useAnalysisSession();
  const abortController = useRef<AbortController | null>(null);
  const isSubmitting = useRef(false);
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState(
    searchParams.get("projectId") ?? "",
  );
  const [isLoadingProjects, setIsLoadingProjects] = useState(true);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [projectReloadCounter, setProjectReloadCounter] = useState(0);
  const [isLoading, setIsLoading] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isInfoOpen, setIsInfoOpen] = useState(false);

  useEffect(() => {
    const accessToken = session?.access_token;
    const userId = session?.user.id;
    if (!accessToken || !userId) {
      return;
    }

    let active = true;
    setIsLoadingProjects(true);
    setProjects([]);
    setProjectError(null);
    void listProjects(accessToken, userId)
      .then((items) => {
        if (!active) {
          return;
        }
        setProjects(items);
        const requestedProjectId = searchParams.get("projectId");
        setSelectedProjectId((current) => {
          if (items.some((project) => project.id === requestedProjectId)) {
            return requestedProjectId ?? "";
          }
          if (items.some((project) => project.id === current)) {
            return current;
          }
          return items[0]?.id ?? "";
        });
      })
      .catch((caughtError: unknown) => {
        if (active) {
          setProjects([]);
          setProjectError(getErrorMessage(caughtError));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingProjects(false);
        }
      });

    return () => {
      active = false;
    };
  }, [projectReloadCounter, searchParams, session?.access_token, session?.user.id]);

  useEffect(() => {
    return () => {
      const controller = abortController.current;
      abortController.current = null;
      controller?.abort();
    };
  }, []);

  async function handleSubmit(description: string, preset: Preset) {
    if (isSubmitting.current) {
      return;
    }
    setError(null);
    setStatus("Analyzing and saving your brief…");
    setAnalysis(null);
    setIsLoading(true);
    const accessToken = session?.access_token;
    const userId = session?.user.id;
    if (!accessToken || !userId || !selectedProjectId) {
      setIsLoading(false);
      setError("Choose a project and make sure you are signed in before continuing.");
      return;
    }
    isSubmitting.current = true;
    const controller = new AbortController();
    abortController.current = controller;
    const isActiveRequest = () =>
      abortController.current === controller && !controller.signal.aborted;

    try {
      const run = await createAnalysisRun(
        accessToken,
        userId,
        selectedProjectId,
        { original_text: description, preset },
        controller.signal,
      );
      if (!isActiveRequest()) {
        return;
      }
      setAnalysis(run.result);
      navigate(`/projects/${encodeURIComponent(run.project_id)}`);
    } catch (caughtError) {
      if (
        isActiveRequest() &&
        !(caughtError instanceof Error && caughtError.name === "AbortError")
      ) {
        setError(getErrorMessage(caughtError));
      }
    } finally {
      if (abortController.current === controller) {
        abortController.current = null;
        isSubmitting.current = false;
        setIsLoading(false);
        setStatus("");
      }
    }
  }

  function cancelAnalysis() {
    const controller = abortController.current;
    abortController.current = null;
    controller?.abort();
    isSubmitting.current = false;
    setIsLoading(false);
    setStatus("");
    setError(
      "The request was cancelled. If processing had already started, check the project history.",
    );
  }

  return (
    <div className="mx-auto max-w-4xl">
      <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-semibold text-sky-800">New brief</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight text-slate-950 sm:text-4xl">
            Put the idea into words.
          </h1>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-600 sm:text-base">
            Share what you know so far. We’ll separate explicit details from
            open questions—without turning suggestions into confirmed scope.
          </p>
        </div>
        <Button
          className="shrink-0"
          icon={<Icon className="h-4 w-4" name="help" />}
          onClick={() => setIsInfoOpen(true)}
          type="button"
          variant="ghost"
        >
          About this analysis
        </Button>
      </div>

      <Card className="p-5 sm:p-8">
        <div className="mb-7 flex items-start gap-3 border-b border-slate-100 pb-5">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-lg bg-sky-50 text-sky-800">
            <Icon className="h-5 w-5" name="file" />
          </span>
          <div>
            <h2 className="font-semibold text-slate-900">Project description</h2>
            <p className="mt-1 text-sm text-slate-500">
              Start with a rough outline. You can refine it later.
            </p>
          </div>
        </div>
        <div className="mb-7">
          {isLoadingProjects ? (
            <p className="text-sm text-slate-600" role="status">
              Loading your projects…
            </p>
          ) : projectError ? null : projects.length === 0 ? (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm leading-6 text-amber-950">
              <p>Create a project before running a saved analysis.</p>
              <Link className="mt-2 inline-block font-semibold underline" to="/">
                Go to projects
              </Link>
            </div>
          ) : (
            <FormField id="analysis-project" label="Save analysis to" required>
              <select
                className={inputStyles}
                disabled={isLoading}
                id="analysis-project"
                onChange={(event) => setSelectedProjectId(event.currentTarget.value)}
                value={selectedProjectId}
              >
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.title}
                  </option>
                ))}
              </select>
            </FormField>
          )}
          {projectError && (
            <div className="mt-3 rounded-lg border border-rose-200 bg-rose-50 p-4">
              <p className="text-sm text-rose-800" role="alert">
                {projectError}
              </p>
              <Button
                className="mt-3"
                disabled={isLoadingProjects}
                onClick={() => setProjectReloadCounter((count) => count + 1)}
                type="button"
                variant="secondary"
              >
                Retry loading projects
              </Button>
            </div>
          )}
        </div>
        <AnalysisForm
          error={error}
          isReady={!isLoadingProjects && !projectError && projects.length > 0}
          isLoading={isLoading}
          onCancel={cancelAnalysis}
          onSubmit={handleSubmit}
          status={status}
        />
      </Card>

      <div className="mt-5 flex items-start gap-3 px-1 text-xs leading-5 text-slate-500">
        <Icon className="mt-0.5 h-4 w-4 shrink-0" name="info" />
        <p>
          The analysis is stored with the selected project. The API returns the
          completed result after processing; it does not stream partial AI text.
        </p>
      </div>

      <Dialog
        onClose={() => setIsInfoOpen(false)}
        open={isInfoOpen}
        title="What happens to this description?"
      >
        <div className="space-y-4 text-sm leading-6 text-slate-600">
          <p>
            The description and selected project type are sent to the
            authenticated Brief Ready API and saved as a run under the selected
            project.
          </p>
          <p>
            Review the saved output as AI-generated analysis. It is not a
            substitute for confirming the scope with your team.
          </p>
          <Button onClick={() => setIsInfoOpen(false)} type="button">
            Understood
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
