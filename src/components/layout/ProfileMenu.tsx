import { Link } from "react-router-dom";
import { Icon } from "../ui/Icon";

export function ProfileMenu() {
  return (
    <Link
      aria-label="Account settings, sign-in is not connected"
      className="group flex items-center gap-3 rounded-lg p-2 text-left transition hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700"
      to="/settings"
    >
      <span className="grid h-9 w-9 place-items-center rounded-full bg-slate-100 text-slate-600">
        <Icon className="h-4 w-4" name="settings" />
      </span>
      <span className="hidden sm:block">
        <span className="block text-sm font-semibold text-slate-800">Account</span>
        <span className="block text-xs text-slate-500">Sign-in not connected</span>
      </span>
      <Icon
        className="hidden h-4 w-4 text-slate-500 transition group-hover:translate-x-0.5 sm:block"
        name="chevron-right"
      />
    </Link>
  );
}
