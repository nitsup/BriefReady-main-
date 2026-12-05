import { ButtonLink } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";

export function AccountSettingsPage() {
  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-7">
        <p className="text-sm font-semibold text-sky-800">Settings</p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-slate-950">
          Account settings
        </h1>
        <p className="mt-3 text-sm leading-6 text-slate-600">
          Account and profile features will be connected after the backend
          authentication contract is agreed.
        </p>
      </div>

      <Card className="p-5 sm:p-7">
        <div className="flex items-start gap-4">
          <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-slate-100 text-slate-600">
            <Icon className="h-5 w-5" name="settings" />
          </span>
          <div>
            <h2 className="font-semibold text-slate-900">Sign-in is not connected</h2>
            <p className="mt-2 text-sm leading-6 text-slate-600">
              There is no account session or profile data in this frontend yet.
              No login, registration, or logout behavior is simulated.
            </p>
            <ButtonLink className="mt-5" to="/" variant="secondary">
              Return to overview
            </ButtonLink>
          </div>
        </div>
      </Card>
    </div>
  );
}
