import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AnalysisSessionProvider } from "../../app/AnalysisSession";
import { AnalysisPage } from "./AnalysisPage";
import { streamAnalysis } from "../../services/analysis";

vi.mock("../../services/analysis", () => ({
  streamAnalysis: vi.fn(),
}));

function renderAnalysisPage() {
  return render(
    <MemoryRouter initialEntries={["/new"]}>
      <AnalysisSessionProvider>
        <Routes>
          <Route element={<AnalysisPage />} path="/new" />
          <Route element={<p>Workspace route reached</p>} path="/workspace" />
        </Routes>
      </AnalysisSessionProvider>
    </MemoryRouter>,
  );
}

describe("AnalysisPage request lifecycle", () => {
  it("aborts an in-flight analysis when the user cancels", async () => {
    const user = userEvent.setup();
    let requestSignal: AbortSignal | undefined;

    vi.mocked(streamAnalysis).mockImplementation(
      (_request, onStatus, signal) =>
        new Promise((_resolve, reject) => {
          requestSignal = signal;
          onStatus("started");
          signal?.addEventListener(
            "abort",
            () => reject(new DOMException("Aborted", "AbortError")),
            { once: true },
          );
        }),
    );

    renderAnalysisPage();
    await user.type(
      screen.getByRole("textbox", { name: /describe your project/i }),
      "Create a site",
    );
    await user.click(
      screen.getByRole("button", { name: /^Analyze brief$/ }),
    );

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Connected. Analyzing your description…",
    );
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(requestSignal?.aborted).toBe(true);
    await waitFor(() => {
      expect(screen.queryByRole("status")).not.toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Analyze brief" })).toBeEnabled();
  });

  it("renders a rejected API request as an accessible error", async () => {
    const user = userEvent.setup();
    vi.mocked(streamAnalysis).mockRejectedValue(
      new Error("The API address is not configured."),
    );

    renderAnalysisPage();
    await user.type(
      screen.getByRole("textbox", { name: /describe your project/i }),
      "Create a site",
    );
    await user.click(
      screen.getByRole("button", { name: /^Analyze brief$/ }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The API address is not configured.",
    );
    expect(screen.queryByText("Workspace route reached")).not.toBeInTheDocument();
  });
});
