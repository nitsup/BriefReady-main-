import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AnalysisForm } from "./AnalysisForm";
import type { Preset } from "../../types/analysis";

interface HarnessProps {
  onSubmit: (description: string, preset: Preset) => void;
  isLoading?: boolean;
  isReady?: boolean;
  error?: string | null;
  onCancel?: () => void;
}

function FormHarness({
  onSubmit,
  isLoading: initiallyLoading = false,
  isReady = true,
  error = null,
  onCancel = vi.fn(),
}: HarnessProps) {
  const [isLoading, setIsLoading] = useState(initiallyLoading);

  return (
    <AnalysisForm
      error={error}
      isReady={isReady}
      isLoading={isLoading}
      onCancel={() => {
        onCancel();
        setIsLoading(false);
      }}
      onSubmit={onSubmit}
      status={isLoading ? "Connected. Analyzing your description…" : ""}
    />
  );
}

describe("AnalysisForm", () => {
  it("keeps submission disabled for an empty description", () => {
    render(<FormHarness onSubmit={vi.fn()} />);

    expect(screen.getByRole("button", { name: "Analyze brief" })).toBeDisabled();
  });

  it("preserves the exact source text with the selected backend preset", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<FormHarness onSubmit={onSubmit} />);

    await user.type(
      screen.getByRole("textbox", { name: /describe your project/i }),
      "  Build a site with a contact page.  ",
    );
    await user.selectOptions(
      screen.getByRole("combobox", { name: /^Project type/ }),
      "website",
    );
    await user.click(screen.getByRole("button", { name: "Analyze brief" }));

    expect(onSubmit).toHaveBeenCalledWith(
      "  Build a site with a contact page.  ",
      "website",
    );
  });

  it("shows loading state, disables editable controls, and supports cancellation", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    render(<FormHarness onSubmit={vi.fn()} isLoading onCancel={onCancel} />);

    expect(screen.getByRole("status")).toHaveTextContent(
      "Connected. Analyzing your description…",
    );
    expect(
      screen.getByRole("textbox", { name: /describe your project/i }),
    ).toBeDisabled();
    expect(screen.getByRole("combobox")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Analyzing…" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(onCancel).toHaveBeenCalledOnce();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("announces API errors", () => {
    render(
      <FormHarness
        error="The analysis provider is unavailable."
        onSubmit={vi.fn()}
      />,
    );

    expect(screen.getByRole("alert")).toHaveTextContent(
      "The analysis provider is unavailable.",
    );
  });
});
