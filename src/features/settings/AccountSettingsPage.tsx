import { Link } from "react-router-dom";
import { useAuthSession } from "../../app/AuthSession";
import { ButtonLink } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";

export function AccountSettingsPage() {
  const { session } = useAuthSession();

  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-7">
        <p className="text-sm font-semibold text-sky-800">Settings</p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-slate-950">
          Account settings
        </h1>
        <p className="mt-3 text-sm leading-6 text-slate-600">
          Your account is managed securely by Supabase Auth.
        </p>
      </div>

      <Card className="p-5 sm:p-7">
        <div className="flex items-start gap-4">
          <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-slate-100 text-slate-600">
            <Icon className="h-5 w-5" name="settings" />
          </span>
          <div className="min-w-0">
            <h2 className="font-semibold text-slate-900">Signed in account</h2>
            <p className="mt-2 break-all text-sm leading-6 text-slate-600">
              {session?.user.email ?? "Email address unavailable"}
            </p>
            <p className="mt-2 text-xs leading-5 text-slate-500">
              Passwords and authentication credentials are not stored by this
              frontend.
            </p>
            <div className="mt-5 flex flex-wrap gap-3">
              <ButtonLink to="/forgot-password" variant="secondary">
                Reset password
              </ButtonLink>
              <Link
                className="inline-flex min-h-10 items-center rounded-lg px-4 py-2 text-sm font-semibold text-sky-800 hover:bg-sky-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700"
                to="/"
              >
                Back to projects
              </Link>
            </div>
          </div>
        </div>
      </Card>
    </div>
  );
}
