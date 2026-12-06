import { describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import {
  AnalysisSessionProvider,
  useAnalysisSession,
} from "../../app/AnalysisSession";
import { AnalysisPage } from "./AnalysisPage";
import { streamAnalysis } from "../../services/analysis";
import type { AnalyzeResponse } from "../../types/analysis";

vi.mock("../../services/analysis", () => ({
  streamAnalysis: vi.fn(),
}));

function renderAnalysisPage() {
  return render(
    <MemoryRouter initialEntries={["/new"]}>
      <AnalysisSessionProvider>
        <AnalysisResultProbe />
        <Routes>
          <Route element={<AnalysisPage />} path="/new" />
          <Route element={<p>Workspace route reached</p>} path="/workspace" />
        </Routes>
      </AnalysisSessionProvider>
    </MemoryRouter>,
  );
}

function AnalysisResultProbe() {
  const { analysis } = useAnalysisSession();
  return (
    <span data-testid="analysis-result">
      {analysis?.original_text ?? "No analysis"}
    </span>
  );
}

function createDeferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((resolvePromise) => {
    resolve = resolvePromise;
  });
  return { promise, resolve };
}

function createAnalysisResult(originalText: string): AnalyzeResponse {
  return {
    original_text: originalText,
    preset: "general",
    confirmed: [],
    unclear: [],
    missing: [],
    draft_brief: { text: "", email_text: "", whatsapp_text: "" },
    deliverables_checklist: [],
    client_questions: [],
  };
}

describe("AnalysisPage request lifecycle", () => {
  it("cancels work, ignores a late result, and allows a new analysis", async () => {
    const cancelledRequest = createDeferred<AnalyzeResponse>();
    const nextRequest = createDeferred<AnalyzeResponse>();
    const signals: AbortSignal[] = [];
    const statusCallbacks: Array<(status: string) => void> = [];

    vi.mocked(streamAnalysis).mockImplementation(
      (_request, onStatus, signal) => {
        if (!signal) {
          throw new Error("The analysis request did not receive an abort signal.");
        }
        signals.push(signal);
        statusCallbacks.push(onStatus);
        onStatus("started");
        return signals.length === 1
          ? cancelledRequest.promise
          : nextRequest.promise;
      },
    );

    try {
      renderAnalysisPage();
      const description = screen.getByRole("textbox", {
        name: /describe your project/i,
      });
      const submitButton = screen.getByRole("button", {
        name: /^Analyze brief$/,
      });
      const analysisResult = screen.getByTestId("analysis-result");

      fireEvent.change(description, { target: { value: "Create a site" } });
      fireEvent.click(submitButton);
      const firstStatus = screen.getByRole("status");
      expect(firstStatus).toHaveTextContent(
        "Connected. Analyzing your description…",
      );

      fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
      expect(signals[0].aborted).toBe(true);
      expect(firstStatus).not.toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Analyze brief" }),
      ).toBeEnabled();

      fireEvent.click(submitButton);
      expect(signals).toHaveLength(2);
      const activeStatus = screen.getByRole("status");
      expect(activeStatus).toHaveTextContent(
        "Connected. Analyzing your description…",
      );

      await act(async () => {
        statusCallbacks[0]("stale status");
        cancelledRequest.resolve(createAnalysisResult("Stale result"));
      });
      expect(activeStatus).not.toHaveTextContent("stale status");
      expect(
        screen.queryByText("Workspace route reached"),
      ).not.toBeInTheDocument();
      expect(analysisResult).toHaveTextContent("No analysis");

      await act(async () => {
        nextRequest.resolve(createAnalysisResult("Current result"));
      });
      expect(screen.getByText("Workspace route reached")).toBeInTheDocument();
      expect(analysisResult).toHaveTextContent("Current result");
    } finally {
      await act(async () => {
        cancelledRequest.resolve(createAnalysisResult("Cleanup result"));
        nextRequest.resolve(createAnalysisResult("Cleanup result"));
        await Promise.all([cancelledRequest.promise, nextRequest.promise]);
      });
    }
  });

  it("renders a rejected API request as an accessible error", async () => {
    vi.mocked(streamAnalysis).mockRejectedValue(
      new Error("The API address is not configured."),
    );

    renderAnalysisPage();
    fireEvent.change(
      screen.getByRole("textbox", { name: /describe your project/i }),
      { target: { value: "Create a site" } },
    );
    fireEvent.click(screen.getByRole("button", { name: /^Analyze brief$/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The API address is not configured.",
    );
    expect(screen.queryByText("Workspace route reached")).not.toBeInTheDocument();
  });
});
