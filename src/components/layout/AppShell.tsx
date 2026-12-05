import { Link, Outlet } from "react-router-dom";
import { MobileNavigation } from "./MobileNavigation";
import { PrimaryNavigation } from "./PrimaryNavigation";
import { TopBar } from "./TopBar";
import { Icon } from "../ui/Icon";

export function AppShell() {
  return (
    <div className="min-h-screen bg-[#f5f7f9] text-slate-950">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[252px] flex-col border-r border-slate-200 bg-white px-4 py-6 md:flex">
        <Link
          aria-label="Brief Ready overview"
          className="mb-10 flex items-center gap-3 rounded-lg px-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700"
          to="/"
        >
          <span className="grid h-10 w-10 place-items-center rounded-xl bg-slate-950 text-sm font-bold tracking-tight text-white">
            BR
          </span>
          <span>
            <span className="block text-[15px] font-bold tracking-tight text-slate-950">
              Brief Ready
            </span>
            <span className="block text-xs text-slate-500">Structured project briefs</span>
          </span>
        </Link>

        <p className="mb-3 px-3 text-[10px] font-bold uppercase tracking-[0.16em] text-slate-500">
          Workspace
        </p>
        <PrimaryNavigation />

        <div className="mt-auto rounded-xl border border-slate-200 bg-slate-50 p-4">
          <div className="flex items-center gap-2 text-slate-700">
            <Icon className="h-4 w-4 text-sky-800" name="info" />
            <p className="text-xs font-semibold">Session-only mode</p>
          </div>
          <p className="mt-2 text-xs leading-5 text-slate-500">
            Analysis is not saved and clears on refresh.
          </p>
        </div>
      </aside>

      <div className="min-h-screen md:pl-[252px]">
        <TopBar />
        <main className="mx-auto w-full max-w-[1440px] px-4 pb-24 pt-7 sm:px-8 sm:pt-9 md:pb-10">
          <Outlet />
        </main>
      </div>

      <MobileNavigation />
    </div>
  );
}
