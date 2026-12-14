import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useAuthSession } from "../../app/AuthSession";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import { Notice } from "../../components/ui/Notice";
import type { AnalyzeResponse } from "../../types/analysis";
import {
  listAnalysisRuns,
  type AnalysisRun,
  type Project,
} from "../../services/projects";
import { getE2Project } from "../../services/e2";
import { ApiError } from "../../services/api";
import { AssistantPanel } from "./AssistantPanel";
import { DeliverablesChecklist } from "./DeliverablesChecklist";
import { DraftBrief } from "./DraftBrief";
import { MissingInformationPanel } from "./MissingInformationPanel";
import { RequirementsPanel } from "./RequirementsPanel";
import { SuggestionsPanel } from "./SuggestionsPanel";
import { CanonicalStatePanel } from "./CanonicalStatePanel";
import { ProjectConversations } from "./ProjectConversations";
import { ProposalReviewPanel } from "./ProposalReviewPanel";

function WorkspaceEmptyState({ projectId = "" }: { projectId?: string }) {
  return (
    <Card className="mx-auto max-w-2xl px-6 py-12 text-center sm:px-10">
      <span className="mx-auto grid h-12 w-12 place-items-center rounded-xl bg-slate-100 text-slate-600">
        <Icon className="h-6 w-6" name="folder" />
      </span>
      <h1 className="mt-5 text-2xl font-semibold tracking-tight text-slate-950">
        No saved analysis yet
      </h1>
      <p className="mx-auto mt-3 max-w-lg text-sm leading-6 text-slate-600">
        This project does not have any saved analysis runs. Start an analysis
        and its result will appear here.
      </p>
      <ButtonLink
        className="mt-6"
        to={projectId ? `/new?projectId=${encodeURIComponent(projectId)}` : "/new"}
      >
        Start an analysis
      </ButtonLink>
    </Card>
  );
}

interface WorkspacePageProps {
  analysis?: AnalyzeResponse;
}

export function AnalysisWorkspace({ analysis }: WorkspacePageProps) {
  if (!analysis) {
    return <WorkspaceEmptyState />;
  }

  const sections = [
    { href: "#requirements", label: "Requirements" },
    { href: "#missing-information", label: "Open questions" },
    { href: "#assistant", label: "Client questions" },
    { href: "#draft-brief", label: "Draft brief" },
    { href: "#suggestions", label: "Suggestions" },
  ];

  return (
    <div className="mx-auto max-w-7xl">
      <div className="mb-6 flex flex-col justify-between gap-4 border-b border-slate-200 pb-5 sm:flex-row sm:items-end">
        <div>
          <div className="mb-2 flex items-center gap-2 text-sm text-slate-500">
            <Link className="hover:text-slate-900" to="/new">
              New brief
            </Link>
            <Icon className="h-3.5 w-3.5" name="chevron-right" />
            <span>Analysis workspace</span>
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-950 sm:text-3xl">
            Brief analysis
          </h1>
          <p className="mt-2 text-sm text-slate-600">
            Review this saved AI analysis. It remains attached to its project.
          </p>
        </div>
        <span className="inline-flex w-fit items-center gap-2 rounded-full bg-slate-200/70 px-3 py-1.5 text-xs font-medium capitalize text-slate-700">
          {analysis.preset.replaceAll("_", " ")}
        </span>
      </div>

      <nav
        aria-label="Workspace sections"
        className="-mx-4 mb-6 flex gap-1 overflow-x-auto border-b border-slate-200 px-4 sm:mx-0 sm:px-0"
      >
        {sections.map((section) => (
          <a
            className="shrink-0 rounded-t-md border-b-2 border-transparent px-3 py-3 text-sm font-medium text-slate-600 transition hover:border-slate-400 hover:text-slate-950 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700"
            href={section.href}
            key={section.href}
          >
            {section.label}
          </a>
        ))}
      </nav>

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.35fr)_minmax(340px,0.65fr)]">
        <div className="space-y-5">
          <Card className="p-5 sm:p-6">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Original description
                </p>
                <h2 className="mt-1 text-sm font-semibold text-slate-900">
                  Source text
                </h2>
              </div>
              <span className="text-xs text-slate-500">
                {analysis.original_text.length.toLocaleString()} characters
              </span>
            </div>
            <p className="mt-4 max-h-48 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-4 text-sm leading-6 text-slate-700">
              {analysis.original_text}
            </p>
          </Card>

          <Notice title="Assumptions and conflicts are not reported" tone="warning">
            The current API has no fields for assumptions or conflicting
            requirements. Their absence here does not mean none exist; review the
            source text and clarify open points with your team.
          </Notice>

          <RequirementsPanel analysis={analysis} />
          <DeliverablesChecklist items={analysis.deliverables_checklist} />
          <DraftBrief brief={analysis.draft_brief} />
        </div>

        <aside aria-label="Analysis details" className="space-y-5">
          <MissingInformationPanel analysis={analysis} />
          <AssistantPanel analysis={analysis} />
          <SuggestionsPanel />
        </aside>
      </div>
    </div>
  );
}

export function WorkspacePage() {
  const { projectId = "" } = useParams();
  const { session } = useAuthSession();
  const navigate = useNavigate();
  const [project, setProject] = useState<Project | null>(null);
  const [runs, setRuns] = useState<AnalysisRun[]>([]);
  const [selectedRunId, setSelectedRunId] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingAnalysis, setIsLoadingAnalysis] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [reloadCounter, setReloadCounter] = useState(0);
  const [stateReloadKey, setStateReloadKey] = useState(0);
  const [stateVersion, setStateVersion] = useState<number | null>(null);
  const selectedRun = runs.find((run) => run.id === selectedRunId) ?? runs[0];
  const handleStateVersionChange = useCallback((version: number | null) => {
    setStateVersion(version);
  }, []);
  const refreshState = useCallback(() => {
    setStateReloadKey((count) => count + 1);
  }, []);

  useEffect(() => {
    const accessToken = session?.access_token;
    const userId = session?.user.id;
    if (!accessToken || !userId || !projectId) {
      return;
    }

    let active = true;
    setIsLoading(true);
    setProject(null);
    setRuns([]);
    setSelectedRunId("");
    setStateVersion(null);
    setError(null);
    setAnalysisError(null);
    setIsLoadingAnalysis(true);
    void getE2Project(accessToken, userId, projectId)
      .then((projectRecord) => {
        if (active) {
          setProject(projectRecord);
        }
      })
      .catch((caughtError: unknown) => {
        if (active) {
          setError(
            caughtError instanceof ApiError || caughtError instanceof Error
              ? caughtError.message
              : "The project could not be loaded.",
          );
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });
    void listAnalysisRuns(accessToken, userId, projectId)
      .then((analysisRuns) => {
        if (active) {
          setRuns(analysisRuns);
          setSelectedRunId(analysisRuns[0]?.id ?? "");
        }
      })
      .catch((caughtError: unknown) => {
        if (active) {
          setAnalysisError(
            caughtError instanceof ApiError || caughtError instanceof Error
              ? caughtError.message
              : "Saved analysis history could not be loaded.",
          );
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingAnalysis(false);
        }
      });

    return () => {
      active = false;
    };
  }, [projectId, reloadCounter, session?.access_token, session?.user.id]);

  if (isLoading) {
    return (
      <Card className="mx-auto max-w-2xl p-8 text-center">
        <p className="text-sm text-slate-600" role="status">
          Loading project…
        </p>
      </Card>
    );
  }

  if (error || !project) {
    return (
      <Card className="mx-auto max-w-2xl p-6 sm:p-8">
        <h1 className="text-xl font-semibold text-slate-950">
          Project unavailable
        </h1>
        <p className="mt-3 text-sm leading-6 text-slate-600" role="alert">
          {error ?? "The project could not be found."}
        </p>
        <ButtonLink className="mt-5" to="/">
          Return to projects
        </ButtonLink>
        <Button
          className="mt-5"
          onClick={() => setReloadCounter((count) => count + 1)}
          type="button"
          variant="secondary"
        >
          Retry loading project
        </Button>
      </Card>
    );
  }

  return (
    <div className="mx-auto max-w-7xl">
      <div className="mb-6 flex flex-col justify-between gap-4 border-b border-slate-200 pb-5 sm:flex-row sm:items-end">
        <div className="min-w-0">
          <div className="mb-2 flex items-center gap-2 text-sm text-slate-500">
            <Link className="hover:text-slate-900" to="/">
              Projects
            </Link>
            <Icon className="h-3.5 w-3.5" name="chevron-right" />
            <span className="truncate">{project.title}</span>
          </div>
          <h1 className="break-words text-2xl font-semibold tracking-tight text-slate-950 sm:text-3xl">
            {project.title}
          </h1>
          {project.description && (
            <p className="mt-2 max-w-3xl whitespace-pre-wrap text-sm leading-6 text-slate-600">
              {project.description}
            </p>
          )}
        </div>
        <Button
          className="shrink-0"
          onClick={() =>
            navigate(`/new?projectId=${encodeURIComponent(project.id)}`)
          }
          type="button"
        >
          New analysis
        </Button>
      </div>

      {runs.length > 0 && (
        <div className="mb-6">
          <label
            className="mb-2 block text-sm font-semibold text-slate-800"
            htmlFor="analysis-history"
          >
            Saved analysis
          </label>
          <select
            className="block w-full max-w-xl rounded-lg border border-slate-300 bg-white px-3.5 py-3 text-sm text-slate-900 shadow-sm focus:border-sky-700 focus:outline-none focus:ring-4 focus:ring-sky-700/10"
            id="analysis-history"
            onChange={(event) => setSelectedRunId(event.currentTarget.value)}
            value={selectedRun?.id ?? ""}
          >
            {runs.map((run) => (
              <option key={run.id} value={run.id}>
                {new Date(run.created_at).toLocaleString()} ·{" "}
                {run.preset.replaceAll("_", " ")}
              </option>
            ))}
          </select>
        </div>
      )}

      <div className="space-y-5">
        <CanonicalStatePanel
          accessToken={session?.access_token ?? ""}
          onVersionChange={handleStateVersionChange}
          projectId={project.id}
          reloadKey={stateReloadKey}
          userId={session?.user.id ?? ""}
        />
        <div className="grid items-start gap-5 xl:grid-cols-2">
          <ProjectConversations
            accessToken={session?.access_token ?? ""}
            projectId={project.id}
            stateVersion={stateVersion}
            userId={session?.user.id ?? ""}
          />
          <ProposalReviewPanel
            accessToken={session?.access_token ?? ""}
            onStateChanged={refreshState}
            projectId={project.id}
            stateVersion={stateVersion}
            userId={session?.user.id ?? ""}
          />
        </div>
      </div>

      <section aria-label="Saved analysis history" className="mt-8">
        <h2 className="mb-4 text-lg font-semibold text-slate-950">
          Saved analyses
        </h2>
        {isLoadingAnalysis ? (
          <Card className="p-6 text-sm text-slate-600">
            <p role="status">Loading saved analysis history…</p>
          </Card>
        ) : analysisError ? (
          <Card className="p-6">
            <p className="text-sm text-rose-800" role="alert">
              Saved analysis history is unavailable: {analysisError}
            </p>
            <Button
              className="mt-4"
              onClick={() => setReloadCounter((count) => count + 1)}
              type="button"
              variant="secondary"
            >
              Retry analysis history
            </Button>
          </Card>
        ) : runs.length === 0 ? (
          <WorkspaceEmptyState projectId={project.id} />
        ) : (
          <AnalysisWorkspace analysis={selectedRun?.result} />
        )}
      </section>
    </div>
  );
}
