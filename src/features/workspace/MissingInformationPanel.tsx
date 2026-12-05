import { Badge } from "../../components/ui/Badge";
import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import type { AnalyzeResponse } from "../../types/analysis";

interface MissingInformationPanelProps {
  analysis: AnalyzeResponse;
}

export function MissingInformationPanel({
  analysis,
}: MissingInformationPanelProps) {
  return (
    <Card className="scroll-mt-24 p-5 sm:p-6" id="missing-information">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Icon className="h-5 w-5 text-amber-700" name="help" />
            <h2 className="text-base font-semibold text-slate-950">
              Still to clarify
            </h2>
          </div>
          <p className="mt-1 text-sm text-slate-500">
            Open decisions returned for this project type.
          </p>
        </div>
        <Badge tone={analysis.missing.length ? "amber" : "green"}>
          {analysis.missing.length}
        </Badge>
      </div>

      {analysis.missing.length > 0 ? (
        <ul className="mt-5 space-y-2.5">
          {analysis.missing.map((item) => (
            <li className="flex items-start gap-3 text-sm leading-6" key={item}>
              <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500" />
              <span className="text-slate-700">{item}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-5 rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          The analyzer returned no missing decisions for this preset.
        </p>
      )}
    </Card>
  );
}
