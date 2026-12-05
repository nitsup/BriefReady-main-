import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { AnalysisPage } from "../features/analysis/AnalysisPage";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { AccountSettingsPage } from "../features/settings/AccountSettingsPage";
import { WorkspacePage } from "../features/workspace/WorkspacePage";
import { ButtonLink } from "../components/ui/Button";
import { AnalysisSessionProvider } from "./AnalysisSession";

function NotFoundPage() {
  return (
    <section className="mx-auto max-w-xl py-20 text-center">
      <p className="text-sm font-semibold text-sky-800">404</p>
      <h1 className="mt-3 text-3xl font-semibold tracking-tight">Page not found</h1>
      <p className="mt-3 text-slate-600">That page is not part of this workspace.</p>
      <ButtonLink className="mt-6" to="/">
        Go to overview
      </ButtonLink>
    </section>
  );
}

export function AppRoutes() {
  return (
    <BrowserRouter>
      <AnalysisSessionProvider>
        <Routes>
          <Route element={<AppShell />}>
            <Route element={<DashboardPage />} index />
            <Route element={<AnalysisPage />} path="new" />
            <Route element={<WorkspacePage />} path="workspace" />
            <Route element={<AccountSettingsPage />} path="settings" />
            <Route element={<NotFoundPage />} path="*" />
          </Route>
        </Routes>
      </AnalysisSessionProvider>
    </BrowserRouter>
  );
}
