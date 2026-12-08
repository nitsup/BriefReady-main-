import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuthSession } from "../../app/AuthSession";
import { Button } from "../ui/Button";
import { Icon } from "../ui/Icon";

export function ProfileMenu() {
  const { session, signOut } = useAuthSession();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);

  async function handleSignOut() {
    setError(null);
    try {
      await signOut();
      navigate("/login", { replace: true });
    } catch (caughtError) {
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "You could not be signed out. Please try again.",
      );
    }
  }

  return (
    <div className="flex items-center gap-2">
      <Link
        aria-label="Account settings"
        className="group flex min-w-0 items-center gap-3 rounded-lg p-2 text-left transition hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700"
        to="/settings"
      >
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-slate-100 text-slate-600">
          <Icon className="h-4 w-4" name="settings" />
        </span>
        <span className="hidden min-w-0 sm:block">
          <span className="block text-sm font-semibold text-slate-800">Account</span>
          <span className="block max-w-36 truncate text-xs text-slate-500">
            {session?.user.email ?? "Signed in"}
          </span>
        </span>
        <Icon
          className="hidden h-4 w-4 text-slate-500 transition group-hover:translate-x-0.5 sm:block"
          name="chevron-right"
        />
      </Link>
      <Button
        aria-label="Sign out"
        className="h-9 min-h-9 px-3"
        onClick={() => void handleSignOut()}
        type="button"
        variant="ghost"
      >
        Sign out
      </Button>
      {error && (
        <p
          className="fixed right-4 top-[76px] z-50 max-w-xs rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs leading-5 text-rose-800 shadow-md"
          role="alert"
        >
          {error}
        </p>
      )}
    </div>
  );
}
