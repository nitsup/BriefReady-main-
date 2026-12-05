import { Badge } from "../../components/ui/Badge";
import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import type { AnalyzeResponse } from "../../types/analysis";

interface RequirementsPanelProps {
  analysis: AnalyzeResponse;
}

export function RequirementsPanel({ analysis }: RequirementsPanelProps) {
  const verified = analysis.confirmed.filter((item) => item.quote_verified);
  const needsReview = analysis.confirmed.filter((item) => !item.quote_verified);

  return (
    <Card className="scroll-mt-24 p-5 sm:p-6" id="requirements">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Icon className="h-5 w-5 text-emerald-700" name="check" />
            <h2 className="text-base font-semibold text-slate-950">
              Confirmed details
            </h2>
          </div>
          <p className="mt-1 text-sm text-slate-500">
            Only source-verified items are shown as confirmed.
          </p>
        </div>
        <Badge tone="green">{verified.length} verified</Badge>
      </div>

      {verified.length > 0 ? (
        <ul className="mt-5 divide-y divide-slate-100">
          {verified.map((item, index) => (
            <li className="py-4 first:pt-0 last:pb-0" key={`${item.quote}-${index}`}>
              <p className="text-sm leading-6 text-slate-800">{item.detail}</p>
              <blockquote className="mt-2 border-l-2 border-emerald-300 pl-3 text-sm italic leading-6 text-slate-600">
                “{item.quote}”
              </blockquote>
              {typeof item.start_index === "number" &&
                typeof item.end_index === "number" && (
                  <p className="mt-2 text-xs tabular-nums text-slate-500">
                    Source characters {item.start_index}–{item.end_index} (end exclusive)
                  </p>
                )}
            </li>
          ))}
        </ul>
      ) : (
        <div className="mt-5 rounded-lg border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center">
          <p className="text-sm font-medium text-slate-700">
            No confirmed details found
          </p>
          <p className="mt-1 text-sm text-slate-500">
            The analyzer did not find an explicit, source-verified requirement.
          </p>
        </div>
      )}

      {needsReview.length > 0 && (
        <div className="mt-5 border-t border-slate-100 pt-4">
          <h3 className="text-sm font-semibold text-amber-900">Needs review</h3>
          <ul className="mt-2 list-inside list-disc space-y-1 text-sm text-amber-900">
            {needsReview.map((item, index) => (
              <li key={`${item.quote}-${index}`}>{item.detail}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="mt-6 border-t border-slate-100 pt-5">
        <div className="flex items-center gap-2">
          <Icon className="h-4 w-4 text-amber-700" name="lightbulb" />
          <h3 className="text-sm font-semibold text-slate-900">Unclear wording</h3>
        </div>
        {analysis.unclear.length > 0 ? (
          <ul className="mt-3 space-y-3">
            {analysis.unclear.map((item, index) => (
              <li
                className="rounded-lg bg-amber-50/80 px-3.5 py-3"
                key={`${item.phrase}-${index}`}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-amber-950">
                    {item.phrase}
                  </span>
                  <Badge className="!px-2 !py-0.5" tone="amber">
                    {item.quote_verified ? "In source" : "Not source-verified"}
                  </Badge>
                </div>
                <blockquote className="mt-1 text-xs italic leading-5 text-amber-900/80">
                  Source: “{item.quote}”
                </blockquote>
                <p className="mt-1 text-sm leading-5 text-amber-900/80">
                  {item.reason}
                </p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-sm text-slate-500">
            No unclear phrases were returned.
          </p>
        )}
      </div>
    </Card>
  );
}
