import { useLocation } from "react-router-dom";
import { ProfileMenu } from "./ProfileMenu";

const titles: Record<string, string> = {
  "/": "Projects",
  "/new": "Start a brief",
  "/workspace": "Brief workspace",
  "/settings": "Account settings",
};

export function TopBar() {
  const { pathname } = useLocation();

  return (
    <header className="sticky top-0 z-20 flex h-[72px] items-center justify-between border-b border-slate-200/80 bg-white/90 px-5 backdrop-blur sm:px-8">
      <div>
        <p className="text-sm font-semibold text-slate-800">
          {titles[pathname] ??
            (pathname.startsWith("/projects/")
              ? "Project workspace"
              : "Brief Ready")}
        </p>
        <p className="mt-0.5 hidden text-xs text-slate-500 sm:block">
          From scattered thoughts to structured projects.
        </p>
      </div>
      <ProfileMenu />
    </header>
  );
}
