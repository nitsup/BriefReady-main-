import { useState, type FormEvent } from "react";
import { Button } from "../../components/ui/Button";
import { FormField, inputStyles } from "../../components/ui/FormField";
import { Icon } from "../../components/ui/Icon";
import type { Preset } from "../../types/analysis";

const presets: { value: Preset; label: string; description: string }[] = [
  {
    value: "general",
    label: "General project",
    description: "A broad starting point for any kind of work.",
  },
  {
    value: "website",
    label: "Website",
    description: "Pages, content, functionality, and delivery.",
  },
  {
    value: "mobile_app",
    label: "Mobile app",
    description: "Platforms, screens, and user flows.",
  },
  {
    value: "ui_ux_design",
    label: "UI/UX design",
    description: "Design scope, users, and handoff.",
  },
];

interface AnalysisFormProps {
  isLoading: boolean;
  isReady: boolean;
  status: string;
  error: string | null;
  onSubmit: (description: string, preset: Preset) => void;
  onCancel: () => void;
}

export function AnalysisForm({
  isLoading,
  isReady,
  status,
  error,
  onSubmit,
  onCancel,
}: AnalysisFormProps) {
  const [description, setDescription] = useState("");
  const [preset, setPreset] = useState<Preset>("general");

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSubmit(description, preset);
  }

  function handlePresetChange(value: string) {
    const option = presets.find((item) => item.value === value);
    if (option) {
      setPreset(option.value);
    }
  }

  const canSubmit = description.trim().length > 0 && isReady && !isLoading;

  return (
    <form className="space-y-7" onSubmit={handleSubmit}>
      <FormField
        hint="Include goals, constraints, deliverables, or anything you already know. Maximum 20,000 characters."
        id="project-description"
        label="Describe your project"
        required
      >
        <textarea
          aria-describedby="project-description-hint project-description-count"
          className={`${inputStyles} min-h-56 resize-y leading-6`}
          disabled={isLoading}
          id="project-description"
          maxLength={20_000}
          onChange={(event) => setDescription(event.currentTarget.value)}
          placeholder="I want to build a website for…"
          required
          value={description}
        />
        <p
          className="text-right text-xs tabular-nums text-slate-500"
          id="project-description-count"
        >
          {description.length.toLocaleString()} / 20,000
        </p>
      </FormField>

      <FormField
        hint="This selects the backend's preset-aware list of project decisions."
        id="project-preset"
        label="Project type"
        required
      >
        <select
          aria-describedby="project-preset-hint"
          className={`${inputStyles} cursor-pointer`}
          disabled={isLoading}
          id="project-preset"
          onChange={(event) => handlePresetChange(event.currentTarget.value)}
          required
          value={preset}
        >
          {presets.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <p className="text-xs text-slate-500">
          {presets.find((option) => option.value === preset)?.description}
        </p>
      </FormField>

      {error && (
        <div
          aria-live="assertive"
          className="flex gap-3 rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"
          role="alert"
        >
          <Icon className="mt-0.5 h-5 w-5 shrink-0" name="alert" />
          <p className="leading-6">{error}</p>
        </div>
      )}

      {isLoading && (
        <div
          aria-live="polite"
          className="flex items-center justify-between gap-4 rounded-lg border border-sky-200 bg-sky-50 px-4 py-3"
          role="status"
        >
          <div className="flex items-center gap-3 text-sm text-sky-950">
            <span
              aria-hidden="true"
              className="h-4 w-4 animate-spin rounded-full border-2 border-sky-700/25 border-t-sky-800 motion-reduce:animate-none"
            />
            <span>{status || "Connecting to the analysis service…"}</span>
          </div>
          <Button onClick={onCancel} type="button" variant="ghost">
            Cancel
          </Button>
        </div>
      )}

      <div className="flex flex-col-reverse items-stretch justify-between gap-3 border-t border-slate-100 pt-5 sm:flex-row sm:items-center">
        <p className="max-w-sm text-xs leading-5 text-slate-500">
          The analysis is saved to the selected project and remains available
          when you return.
        </p>
        <Button
          className="sm:min-w-44"
          disabled={!canSubmit}
          icon={<Icon className="h-4 w-4" name="sparkles" />}
          type="submit"
        >
          {isLoading ? "Analyzing…" : "Analyze brief"}
        </Button>
      </div>
    </form>
  );
}
