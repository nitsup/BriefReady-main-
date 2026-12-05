import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AnalysisSessionProvider } from "../../app/AnalysisSession";
import type { AnalyzeResponse } from "../../types/analysis";
import { AccountSettingsPage } from "../settings/AccountSettingsPage";
import { AnalysisWorkspace, WorkspacePage } from "./WorkspacePage";

const response: AnalyzeResponse = {
  original_text: "Build a website with a contact page. Make it modern.",
  preset: "website",
  confirmed: [
    {
      detail: "Build a website with a contact page.",
      quote: "Build a website with a contact page.",
      quote_verified: true,
      start_index: 0,
      end_index: 42,
    },
  ],
  unclear: [
    {
      phrase: "modern",
      quote: "modern",
      reason: "The visual style is subjective.",
      quote_verified: true,
      start_index: 51,
      end_index: 57,
    },
  ],
  missing: ["Budget or budget range"],
  draft_brief: {
    text: "Confirmed requirements:\n- Build a website.",
    email_text: "Subject: Brief\nPlease review.",
    whatsapp_text: "Here is the draft brief.",
  },
  deliverables_checklist: [
    {
      item: "Build a website with a contact page.",
      status: "confirmed",
      source_quote: "Build a website with a contact page.",
    },
    {
      item: "Budget or budget range: To be confirmed",
      status: "to_be_confirmed",
      source_quote: null,
    },
  ],
  client_questions: [
    {
      priority: 1,
      topic: "Budget or budget range",
      question: "What budget should we plan around?",
      email_text: "Could you clarify your budget?",
      whatsapp_text: "What budget should we plan around?",
    },
  ],
};

describe("AnalysisWorkspace", () => {
  it("renders the analysis response fields and source verification", () => {
    render(
      <MemoryRouter>
        <AnalysisWorkspace analysis={response} />
      </MemoryRouter>,
    );

    expect(screen.getByText(response.original_text)).toBeInTheDocument();
    expect(
      screen.getAllByText("Build a website with a contact page.").length,
    ).toBeGreaterThan(0);
    expect(screen.getByText("Source characters 0–42 (end exclusive)")).toBeInTheDocument();
    expect(screen.getByText("modern")).toBeInTheDocument();
    expect(screen.getByText("The visual style is subjective.")).toBeInTheDocument();
    expect(screen.getAllByText("Budget or budget range").length).toBeGreaterThan(0);
    expect(
      screen.getAllByText(/To be confirmed/).length,
    ).toBeGreaterThan(0);

    const questions = screen.getByRole("complementary", {
      name: "Analysis details",
    });
    expect(
      within(questions).getAllByText("What budget should we plan around?"),
    ).toHaveLength(2);
    expect(
      within(questions).getByText("View ready-to-send versions"),
    ).toBeInTheDocument();

    expect(screen.getByRole("heading", { name: "Draft brief" })).toBeInTheDocument();
    expect(screen.getByText(/Confirmed requirements:/)).toBeInTheDocument();
    expect(screen.getByText(/Assumptions and conflicts are not reported/)).toBeInTheDocument();
    expect(
      screen.getByText(/Their absence here does not mean none exist/),
    ).toBeInTheDocument();
  });

  it("explains unsupported suggestions instead of showing invented items", () => {
    render(
      <MemoryRouter>
        <AnalysisWorkspace analysis={response} />
      </MemoryRouter>,
    );

    expect(
      screen.getAllByText(/does not return suggestions or approval actions/i).length,
    ).toBeGreaterThan(0);
    expect(
      screen.queryByRole("button", { name: /accept|reject suggestion/i }),
    ).not.toBeInTheDocument();
  });

  it("does not simulate a signed-in account", () => {
    render(
      <MemoryRouter>
        <AccountSettingsPage />
      </MemoryRouter>,
    );

    expect(screen.getByText("Sign-in is not connected")).toBeInTheDocument();
    expect(
      screen.getByText(/No login, registration, or logout behavior is simulated/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /sign in|log in/i })).not.toBeInTheDocument();
  });

  it("shows an empty state instead of fabricated saved projects", () => {
    render(
      <MemoryRouter initialEntries={["/workspace"]}>
        <AnalysisSessionProvider>
          <Routes>
            <Route element={<WorkspacePage />} path="/workspace" />
          </Routes>
        </AnalysisSessionProvider>
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", { name: "No analysis in this session" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Project saving is not available/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Start a brief" })).toHaveAttribute(
      "href",
      "/new",
    );
  });
});
