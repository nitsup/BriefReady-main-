import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAnalysisSession } from "../../app/AnalysisSession";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Dialog } from "../../components/ui/Dialog";
import { Icon } from "../../components/ui/Icon";
import { AnalysisForm } from "./AnalysisForm";
import { streamAnalysis } from "../../services/analysis";
import { ApiError } from "../../services/api";
import type { AnalyzeResponse, Preset } from "../../types/analysis";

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
  const { setAnalysis } = useAnalysisSession();
  const abortController = useRef<AbortController | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isInfoOpen, setIsInfoOpen] = useState(false);

  useEffect(() => {
    return () => {
      const controller = abortController.current;
      abortController.current = null;
      controller?.abort();
    };
  }, []);

  async function handleSubmit(description: string, preset: Preset) {
    setError(null);
    setStatus("");
    setAnalysis(null);
    setIsLoading(true);
    const controller = new AbortController();
    abortController.current = controller;
    const isActiveRequest = () =>
      abortController.current === controller && !controller.signal.aborted;

    try {
      const analysis: AnalyzeResponse = await streamAnalysis(
        { original_text: description, preset },
        (nextStatus) => {
          if (!isActiveRequest()) {
            return;
          }
          setStatus(
            nextStatus === "started"
              ? "Connected. Analyzing your description…"
              : nextStatus === "complete"
                ? "Analysis complete."
                : nextStatus,
          );
        },
        controller.signal,
      );
      if (!isActiveRequest()) {
        return;
      }
      setAnalysis(analysis);
      navigate("/workspace");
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
        setIsLoading(false);
        setStatus("");
      }
    }
  }

  function cancelAnalysis() {
    const controller = abortController.current;
    abortController.current = null;
    controller?.abort();
    setIsLoading(false);
    setStatus("");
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
        <AnalysisForm
          error={error}
          isLoading={isLoading}
          onCancel={cancelAnalysis}
          onSubmit={handleSubmit}
          status={status}
        />
      </Card>

      <div className="mt-5 flex items-start gap-3 px-1 text-xs leading-5 text-slate-500">
        <Icon className="mt-0.5 h-4 w-4 shrink-0" name="info" />
        <p>
          The current backend returns a complete analysis after processing. It
          does not stream partial AI text or save projects.
        </p>
      </div>

      <Dialog
        onClose={() => setIsInfoOpen(false)}
        open={isInfoOpen}
        title="What happens to this description?"
      >
        <div className="space-y-4 text-sm leading-6 text-slate-600">
          <p>
            The description and selected project type are sent to the configured
            Brief Ready API for analysis.
          </p>
          <p>
            This frontend does not save the result as a project. Backend data
            handling depends on the deployed service configuration.
          </p>
          <Button onClick={() => setIsInfoOpen(false)} type="button">
            Understood
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
