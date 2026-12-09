import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuthSession } from "../../app/AuthSession";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Dialog } from "../../components/ui/Dialog";
import { FormField, inputStyles } from "../../components/ui/FormField";
import { Icon } from "../../components/ui/Icon";
import {
  createProject,
  deleteProject,
  listProjects,
  updateProject,
  type Project,
  type ProjectStatus,
} from "../../services/projects";
import { ApiError } from "../../services/api";
import { ProjectTypeField } from "./ProjectTypeField";
import { projectTypeLabel, type ProjectType } from "../../types/project";

type DialogMode = "create" | "edit" | "delete" | null;

function getErrorMessage(error: unknown): string {
  return error instanceof ApiError || error instanceof Error
    ? error.message
    : "The request could not be completed. Please try again.";
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Recently updated"
    : `Updated ${date.toLocaleDateString()}`;
}

export function DashboardPage() {
  const { session } = useAuthSession();
  const navigate = useNavigate();
  const [projects, setProjects] = useState<Project[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadCounter, setReloadCounter] = useState(0);
  const [dialogMode, setDialogMode] = useState<DialogMode>(null);
  const [selectedProject, setSelectedProject] = useState<Project | null>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [status, setStatus] = useState<ProjectStatus>("draft");
  const [projectType, setProjectType] = useState<ProjectType | "">("");
  const [customProjectType, setCustomProjectType] = useState("");

  useEffect(() => {
    const accessToken = session?.access_token;
    const userId = session?.user.id;
    if (!accessToken || !userId) {
      return;
    }

    let active = true;
    setIsLoading(true);
    setProjects([]);
    setLoadError(null);
    void listProjects(accessToken, userId)
      .then((items) => {
        if (active) {
          setProjects(items);
        }
      })
      .catch((caughtError: unknown) => {
        if (active) {
          setProjects([]);
          setLoadError(getErrorMessage(caughtError));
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
  }, [reloadCounter, session?.access_token]);

  function openCreateDialog() {
    setSelectedProject(null);
    setTitle("");
    setDescription("");
    setStatus("draft");
    setProjectType("");
    setCustomProjectType("");
    setError(null);
    setDialogMode("create");
  }

  function openEditDialog(project: Project) {
    setSelectedProject(project);
    setTitle(project.title);
    setDescription(project.description);
    setStatus(project.status);
    setProjectType(project.project_type ?? "");
    setCustomProjectType(project.custom_project_type ?? "");
    setError(null);
    setDialogMode("edit");
  }

  function handleStatusChange(value: string) {
    if (
      value === "draft" ||
      value === "active" ||
      value === "completed" ||
      value === "archived"
    ) {
      setStatus(value);
    }
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const accessToken = session?.access_token;
    const userId = session?.user.id;
    if (!accessToken || !userId) {
      setError("Your session has expired. Sign in again to continue.");
      return;
    }

    setIsSaving(true);
    setError(null);
    try {
      if (dialogMode === "create") {
        const project = await createProject(accessToken, userId, {
          title: title.trim(),
          description: description.trim(),
          project_type: projectType || null,
          custom_project_type:
            projectType === "other" ? customProjectType.trim() : null,
          status,
        });
        setProjects((current) => [project, ...current]);
        setDialogMode(null);
        navigate(`/projects/${encodeURIComponent(project.id)}`);
      } else if (dialogMode === "edit" && selectedProject) {
        const project = await updateProject(accessToken, userId, selectedProject.id, {
          title: title.trim(),
          description: description.trim(),
          project_type: projectType || null,
          custom_project_type:
            projectType === "other" ? customProjectType.trim() : null,
          status,
        });
        setProjects((current) =>
          current.map((item) => (item.id === project.id ? project : item)),
        );
        setDialogMode(null);
      }
    } catch (caughtError) {
      setError(getErrorMessage(caughtError));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleDelete() {
    const accessToken = session?.access_token;
    const userId = session?.user.id;
    if (!accessToken || !userId || !selectedProject) {
      setError("Your session expired or the selected project is unavailable.");
      return;
    }

    setIsSaving(true);
    setError(null);
    try {
      await deleteProject(accessToken, userId, selectedProject.id);
      setProjects((current) =>
        current.filter((project) => project.id !== selectedProject.id),
      );
      setDialogMode(null);
      setSelectedProject(null);
    } catch (caughtError) {
      setError(getErrorMessage(caughtError));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <div className="mx-auto max-w-5xl">
      <div className="flex flex-col justify-between gap-5 border-b border-slate-200 pb-7 sm:flex-row sm:items-end">
        <div>
          <p className="text-sm font-semibold text-sky-800">Brief Ready</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight text-slate-950 sm:text-4xl">
            Your projects
          </h1>
          <p className="mt-3 max-w-xl text-sm leading-6 text-slate-600">
            Keep project descriptions and their saved analyses together. AI
            results remain reviewable and do not silently become confirmed scope.
          </p>
        </div>
        <Button
          className="shrink-0"
          icon={<Icon className="h-4 w-4" name="plus" />}
          onClick={openCreateDialog}
          type="button"
        >
          New project
        </Button>
      </div>

      <section aria-labelledby="projects-heading" className="mt-7">
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2
            className="text-lg font-semibold tracking-tight text-slate-900"
            id="projects-heading"
          >
            Saved projects
          </h2>
          {!isLoading && (
            <span className="text-sm text-slate-500">
              {projects.length} {projects.length === 1 ? "project" : "projects"}
            </span>
          )}
        </div>

        {loadError && projects.length > 0 && (
          <p
            className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
            role="alert"
          >
            {loadError}
          </p>
        )}

        {isLoading ? (
          <Card className="p-8 text-center">
            <p className="text-sm text-slate-600" role="status">
              Loading your projects…
            </p>
          </Card>
        ) : loadError && projects.length === 0 ? (
          <Card className="p-6">
            <p className="text-sm leading-6 text-rose-800" role="alert">
              {loadError}
            </p>
            <Button
              className="mt-4"
              onClick={() => setReloadCounter((current) => current + 1)}
              type="button"
              variant="secondary"
            >
              Retry loading projects
            </Button>
          </Card>
        ) : projects.length === 0 ? (
          <Card className="px-6 py-12 text-center sm:px-10">
            <span className="mx-auto grid h-12 w-12 place-items-center rounded-xl bg-slate-100 text-slate-600">
              <Icon className="h-6 w-6" name="folder" />
            </span>
            <h3 className="mt-5 text-lg font-semibold text-slate-950">
              Start with your first project
            </h3>
            <p className="mx-auto mt-2 max-w-md text-sm leading-6 text-slate-600">
              Create a project to save its description and future analysis runs.
            </p>
            <Button className="mt-5" onClick={openCreateDialog} type="button">
              Create project
            </Button>
          </Card>
        ) : (
          <ul className="grid gap-4 md:grid-cols-2">
            {projects.map((project) => (
              <li key={project.id}>
                <Card className="flex h-full flex-col p-5">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <Link
                        className="break-words text-base font-semibold text-slate-950 hover:text-sky-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700"
                        to={`/projects/${encodeURIComponent(project.id)}`}
                      >
                        {project.title}
                      </Link>
                      <p className="mt-1 text-xs capitalize text-slate-500">
                        {project.status.replaceAll("_", " ")}
                      </p>
                      {project.project_type && (
                        <p className="mt-1 text-xs text-slate-600">
                          {project.project_type === "other"
                            ? project.custom_project_type || "Other / custom"
                            : projectTypeLabel(project.project_type)}
                        </p>
                      )}
                    </div>
                    <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium capitalize text-slate-600">
                      {project.status}
                    </span>
                  </div>
                  <p className="mt-4 line-clamp-3 min-h-12 whitespace-pre-wrap text-sm leading-6 text-slate-600">
                    {project.description || "No project description yet."}
                  </p>
                  <div className="mt-auto flex flex-wrap items-center justify-between gap-3 pt-5">
                    <span className="text-xs text-slate-500">
                      {formatDate(project.updated_at)}
                    </span>
                    <div className="flex gap-2">
                      <Button
                        onClick={() => openEditDialog(project)}
                        type="button"
                        variant="secondary"
                      >
                        Edit
                      </Button>
                      <ButtonLink
                        to={`/projects/${encodeURIComponent(project.id)}`}
                        variant="secondary"
                      >
                        Open
                      </ButtonLink>
                    </div>
                  </div>
                  <button
                    className="mt-3 self-start text-xs font-medium text-rose-700 underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-rose-700"
                    onClick={() => {
                      setSelectedProject(project);
                      setError(null);
                      setDialogMode("delete");
                    }}
                    type="button"
                  >
                    Delete project
                  </button>
                </Card>
              </li>
            ))}
          </ul>
        )}
      </section>

      <Dialog
        onClose={() => {
          setDialogMode(null);
          setError(null);
        }}
        open={dialogMode !== null}
        title={
          dialogMode === "create"
            ? "Create a project"
            : dialogMode === "edit"
              ? "Edit project"
              : "Delete project?"
        }
      >
        {dialogMode === "delete" ? (
          <div className="space-y-5">
            <p className="text-sm leading-6 text-slate-600">
              This permanently deletes “{selectedProject?.title}” and its saved
              analysis runs. This action cannot be undone.
            </p>
            {error && (
              <p className="text-sm text-rose-800" role="alert">
                {error}
              </p>
            )}
            <div className="flex justify-end gap-3">
              <Button
                onClick={() => setDialogMode(null)}
                type="button"
                variant="secondary"
              >
                Cancel
              </Button>
              <Button
                className="bg-rose-700 hover:bg-rose-800"
                disabled={isSaving}
                onClick={() => void handleDelete()}
                type="button"
              >
                {isSaving ? "Deleting…" : "Delete project"}
              </Button>
            </div>
          </div>
        ) : (
          <form className="space-y-5" onSubmit={(event) => void handleSave(event)}>
            <FormField id="project-title" label="Project name" required>
              <input
                autoFocus
                className={inputStyles}
                id="project-title"
                maxLength={160}
                onChange={(event) => setTitle(event.currentTarget.value)}
                required
                value={title}
              />
            </FormField>
            <FormField id="project-description" label="Description">
              <textarea
                className={`${inputStyles} min-h-28 resize-y`}
                id="project-description"
                onChange={(event) => setDescription(event.currentTarget.value)}
                rows={4}
                value={description}
              />
            </FormField>
            <ProjectTypeField
              customProjectType={customProjectType}
              onCustomProjectTypeChange={setCustomProjectType}
              onProjectTypeChange={setProjectType}
              projectType={projectType}
            />
            <FormField id="project-status" label="Status">
              <select
                className={inputStyles}
                id="project-status"
                onChange={(event) => handleStatusChange(event.currentTarget.value)}
                value={status}
              >
                <option value="draft">Draft</option>
                <option value="active">Active</option>
                <option value="completed">Completed</option>
                <option value="archived">Archived</option>
              </select>
            </FormField>
            {error && (
              <p className="text-sm text-rose-800" role="alert">
                {error}
              </p>
            )}
            <div className="flex justify-end gap-3">
              <Button
                onClick={() => setDialogMode(null)}
                type="button"
                variant="secondary"
              >
                Cancel
              </Button>
              <Button
                disabled={
                  isSaving ||
                  !title.trim() ||
                  !projectType ||
                  (projectType === "other" && !customProjectType.trim())
                }
                type="submit"
              >
                {isSaving
                  ? "Saving…"
                  : dialogMode === "create"
                    ? "Create project"
                    : "Save changes"}
              </Button>
            </div>
          </form>
        )}
      </Dialog>
    </div>
  );
}
