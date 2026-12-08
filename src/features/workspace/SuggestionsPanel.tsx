import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";

export function SuggestionsPanel() {
  return (
    <Card
      className="scroll-mt-24 border-dashed bg-slate-50/70 p-5 sm:p-6"
      id="suggestions"
    >
      <div className="flex items-start gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-white text-slate-500 ring-1 ring-slate-200">
          <Icon className="h-4 w-4" name="lightbulb" />
        </span>
        <div>
          <h2 className="text-base font-semibold text-slate-800">
            Suggestions
          </h2>
          <p className="mt-1 text-sm leading-6 text-slate-600">
            This saved analysis snapshot does not contain suggestions. Review
            Project discovery above for AI proposals and decide whether to approve
            or reject each one.
          </p>
          <p className="mt-3 text-xs font-medium text-slate-500">
            Proposals stay separate from confirmed information until you approve them.
          </p>
        </div>
      </div>
    </Card>
  );
}
