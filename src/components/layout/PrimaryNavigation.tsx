import { NavLink } from "react-router-dom";
import { Icon, type IconName } from "../ui/Icon";

const navigation: { label: string; to: string; icon: IconName; end?: boolean }[] = [
  { label: "Projects", to: "/", icon: "folder", end: true },
  { label: "New brief", to: "/new", icon: "plus" },
  { label: "Settings", to: "/settings", icon: "settings" },
];

export function PrimaryNavigation() {
  return (
    <nav aria-label="Primary navigation" className="space-y-1">
      {navigation.map((item) => (
        <NavLink
          end={item.end}
          key={item.to}
          to={item.to}
          className={({ isActive }) =>
            `group flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700 ${
              isActive
                ? "bg-slate-900 text-white"
                : "text-slate-600 hover:bg-slate-100 hover:text-slate-950"
            }`
          }
        >
          <Icon className="h-[18px] w-[18px] shrink-0" name={item.icon} />
          {item.label}
        </NavLink>
      ))}
    </nav>
  );
}
