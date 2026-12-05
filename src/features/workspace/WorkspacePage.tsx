import { Link } from "react-router-dom";
import { useAnalysisSession } from "../../app/AnalysisSession";
import { ButtonLink } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import { Notice } from "../../components/ui/Notice";
import type { AnalyzeResponse } from "../../types/analysis";
import { AssistantPanel } from "./AssistantPanel";
import { DeliverablesChecklist } from "./DeliverablesChecklist";
import { DraftBrief } from "./DraftBrief";
import { MissingInformationPanel } from "./MissingInformationPanel";
import { RequirementsPanel } from "./RequirementsPanel";
import { SuggestionsPanel } from "./SuggestionsPanel";

function WorkspaceEmptyState() {
  return (
    <Card className="mx-auto max-w-2xl px-6 py-12 text-center sm:px-10">
      <span className="mx-auto grid h-12 w-12 place-items-center rounded-xl bg-slate-100 text-slate-600">
        <Icon className="h-6 w-6" name="folder" />
      </span>
      <h1 className="mt-5 text-2xl font-semibold tracking-tight text-slate-950">
        No analysis in this session
      </h1>
      <p className="mx-auto mt-3 max-w-lg text-sm leading-6 text-slate-600">
        Project saving is not available in the current backend. Start a brief
        analysis to open a temporary workspace; it will not be stored as a
        project.
      </p>
      <ButtonLink className="mt-6" to="/new">
        Start a brief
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
            Review the returned analysis. This workspace is not saved and will
            clear on refresh.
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
  const { analysis } = useAnalysisSession();
  return <AnalysisWorkspace analysis={analysis ?? undefined} />;
}
