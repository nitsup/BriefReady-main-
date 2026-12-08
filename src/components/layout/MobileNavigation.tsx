import { NavLink } from "react-router-dom";
import { Icon, type IconName } from "../ui/Icon";

const navigation: { label: string; to: string; icon: IconName; end?: boolean }[] = [
  { label: "Projects", to: "/", icon: "folder", end: true },
  { label: "New brief", to: "/new", icon: "plus" },
  { label: "Settings", to: "/settings", icon: "settings" },
];

export function MobileNavigation() {
  return (
    <nav
      aria-label="Mobile navigation"
      className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-3 border-t border-slate-200 bg-white/95 px-2 pb-[env(safe-area-inset-bottom)] pt-2 shadow-[0_-8px_24px_rgba(15,23,42,0.06)] backdrop-blur md:hidden"
    >
      {navigation.map((item) => (
        <NavLink
          end={item.end}
          key={item.to}
          to={item.to}
          className={({ isActive }) =>
            `flex min-h-12 flex-col items-center justify-center gap-1 rounded-lg text-[11px] font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700 ${
              isActive ? "text-sky-800" : "text-slate-500"
            }`
          }
        >
          <Icon className="h-5 w-5" name={item.icon} />
          {item.label}
        </NavLink>
      ))}
    </nav>
  );
}
