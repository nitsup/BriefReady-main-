import { Link } from "react-router-dom";
import { ButtonLink } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";

export function DashboardPage() {
  return (
    <div className="mx-auto max-w-5xl">
      <div className="grid gap-8 pb-8 pt-3 lg:grid-cols-[minmax(0,1.35fr)_minmax(260px,0.65fr)] lg:items-end">
        <div>
          <p className="text-sm font-semibold text-sky-800">Brief Ready</p>
          <h1 className="mt-3 max-w-2xl text-3xl font-semibold leading-tight tracking-tight text-slate-950 sm:text-4xl">
            From scattered thoughts to structured projects.
          </h1>
          <p className="mt-4 max-w-xl text-base leading-7 text-slate-600">
            Bring a project idea into focus. Start with a brief analysis, then
            review what is clear and what still needs an answer.
          </p>
          <ButtonLink
            className="mt-6"
            icon={<Icon className="h-4 w-4" name="plus" />}
            to="/new"
          >
            Start a brief
          </ButtonLink>
        </div>

        <Card className="p-5 sm:p-6">
          <div className="flex items-start gap-3">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-lg bg-sky-50 text-sky-800">
              <Icon className="h-5 w-5" name="info" />
            </span>
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Analysis is not saved
              </h2>
              <p className="mt-2 text-sm leading-6 text-slate-600">
                The current backend can analyze a brief, but it does not yet
                create or save projects. Results stay in memory and clear when
                you refresh the app.
              </p>
            </div>
          </div>
        </Card>
      </div>

      <section aria-labelledby="getting-started-title" className="mt-4">
        <div className="mb-4 flex items-end justify-between gap-4">
          <div>
            <h2
              className="text-lg font-semibold tracking-tight text-slate-900"
              id="getting-started-title"
            >
              A clearer starting point
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              One focused step, with no sample projects or made-up activity.
            </p>
          </div>
          <Link
            className="hidden items-center gap-1 text-sm font-semibold text-sky-800 hover:text-sky-950 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700 sm:inline-flex"
            to="/new"
          >
            Write a brief
            <Icon className="h-4 w-4" name="arrow-up-right" />
          </Link>
        </div>

        <Card className="flex flex-col items-start justify-between gap-6 p-6 sm:flex-row sm:items-center sm:p-8">
          <div className="flex items-start gap-4">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-slate-100 text-slate-700">
              <Icon className="h-5 w-5" name="file" />
            </span>
            <div>
              <h3 className="font-semibold text-slate-900">Start with the idea</h3>
              <p className="mt-1 max-w-xl text-sm leading-6 text-slate-600">
                Describe what you are trying to build. Brief Ready will return
                confirmed details, unclear wording, open decisions, and a draft
                brief.
              </p>
            </div>
          </div>
          <ButtonLink
            className="w-full shrink-0 sm:w-auto"
            to="/new"
            variant="secondary"
          >
            Start analysis
          </ButtonLink>
        </Card>
      </section>
    </div>
  );
}
