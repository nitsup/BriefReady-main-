import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import type { AnalyzeResponse } from "../../types/analysis";

interface AssistantPanelProps {
  analysis: AnalyzeResponse;
}

export function AssistantPanel({ analysis }: AssistantPanelProps) {
  return (
    <Card className="scroll-mt-24 p-5 sm:p-6" id="assistant">
      <div className="flex items-center gap-2">
        <Icon className="h-5 w-5 text-sky-800" name="message" />
        <h2 className="text-base font-semibold text-slate-950">
          Questions to take forward
        </h2>
      </div>
      <p className="mt-1 text-sm text-slate-500">
        Clarification questions returned by this analysis.
      </p>

      {analysis.client_questions.length > 0 ? (
        <ol className="mt-5 space-y-3">
          {analysis.client_questions.map((item) => (
            <li
              className="rounded-lg border border-slate-200 bg-slate-50/70 p-4"
              key={`${item.priority}-${item.topic}`}
            >
              <div className="flex items-start gap-3">
                <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-white text-xs font-semibold text-slate-600 ring-1 ring-slate-200">
                  {item.priority}
                </span>
                <div className="min-w-0">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    {item.topic}
                  </p>
                  <p className="mt-1 text-sm font-medium leading-6 text-slate-900">
                    {item.question}
                  </p>
                  <details className="mt-3 text-sm">
                    <summary className="w-fit cursor-pointer rounded text-sky-800 underline decoration-sky-300 underline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700">
                      View ready-to-send versions
                    </summary>
                    <div className="mt-3 space-y-3 border-l-2 border-slate-200 pl-3">
                      <div>
                        <p className="text-xs font-semibold text-slate-500">Email</p>
                        <p className="mt-1 whitespace-pre-wrap text-slate-700">
                          {item.email_text}
                        </p>
                      </div>
                      <div>
                        <p className="text-xs font-semibold text-slate-500">
                          WhatsApp / chat
                        </p>
                        <p className="mt-1 whitespace-pre-wrap text-slate-700">
                          {item.whatsapp_text}
                        </p>
                      </div>
                    </div>
                  </details>
                </div>
              </div>
            </li>
          ))}
        </ol>
      ) : (
        <p className="mt-5 text-sm text-slate-500">
          No clarification questions were returned.
        </p>
      )}

      <p className="mt-5 border-t border-slate-100 pt-4 text-xs leading-5 text-slate-500">
        These prompts are part of this saved analysis, not conversation messages.
        Use Project discovery above to answer questions in a persisted conversation.
      </p>
    </Card>
  );
}
