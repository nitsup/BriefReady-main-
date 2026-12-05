import { Badge } from "../../components/ui/Badge";
import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import type { ChecklistItem } from "../../types/analysis";

interface DeliverablesChecklistProps {
  items: ChecklistItem[];
}

export function DeliverablesChecklist({
  items,
}: DeliverablesChecklistProps) {
  const confirmedCount = items.filter((item) => item.status === "confirmed").length;

  return (
    <Card className="scroll-mt-24 p-5 sm:p-6" id="deliverables">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Icon className="h-5 w-5 text-slate-700" name="check" />
            <h2 className="text-base font-semibold text-slate-950">
              Deliverables checklist
            </h2>
          </div>
          <p className="mt-1 text-sm text-slate-500">
            Based on the checklist returned by the backend.
          </p>
        </div>
        <Badge tone="neutral">
          {confirmedCount} confirmed / {items.length}
        </Badge>
      </div>

      {items.length > 0 ? (
        <ul className="mt-5 space-y-2">
          {items.map((item, index) => {
            const isConfirmed = item.status === "confirmed";
            return (
              <li
                className="flex flex-col gap-2 rounded-lg border border-slate-100 px-3.5 py-3 sm:flex-row sm:items-start sm:justify-between"
                key={`${item.item}-${index}`}
              >
                <div className="flex items-start gap-2.5">
                  <Icon
                    className={`mt-0.5 h-4 w-4 shrink-0 ${
                      isConfirmed ? "text-emerald-700" : "text-amber-700"
                    }`}
                    name={isConfirmed ? "check" : "clock"}
                  />
                  <div>
                    <p className="text-sm leading-5 text-slate-800">{item.item}</p>
                    {item.source_quote && (
                      <p className="mt-1 text-xs italic text-slate-500">
                        “{item.source_quote}”
                      </p>
                    )}
                  </div>
                </div>
                <Badge className="ml-6 self-start sm:ml-0" tone={isConfirmed ? "green" : "amber"}>
                  {isConfirmed ? "Confirmed" : "To be confirmed"}
                </Badge>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="mt-5 text-sm text-slate-500">
          No checklist items were returned.
        </p>
      )}
    </Card>
  );
}
