import { useState } from "react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import { Toast } from "../../components/ui/Toast";
import type { DraftBrief as DraftBriefData } from "../../types/analysis";

type BriefFormat = keyof DraftBriefData;

const formats: { key: BriefFormat; label: string }[] = [
  { key: "text", label: "Brief" },
  { key: "email_text", label: "Email" },
  { key: "whatsapp_text", label: "WhatsApp" },
];

interface DraftBriefProps {
  brief: DraftBriefData;
}

export function DraftBrief({ brief }: DraftBriefProps) {
  const [format, setFormat] = useState<BriefFormat>("text");
  const [notification, setNotification] = useState<{
    message: string;
    tone: "success" | "error";
  } | null>(null);

  async function copyBrief() {
    try {
      if (!navigator.clipboard) {
        throw new Error("Clipboard access is not available in this browser.");
      }
      await navigator.clipboard.writeText(brief[format]);
      setNotification({ message: "Brief copied to clipboard.", tone: "success" });
    } catch (error) {
      setNotification({
        message:
          error instanceof Error ? error.message : "Could not copy the brief.",
        tone: "error",
      });
    }
  }

  return (
    <Card className="scroll-mt-24 p-5 sm:p-6" id="draft-brief">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Icon className="h-5 w-5 text-slate-700" name="file" />
            <h2 className="text-base font-semibold text-slate-950">Draft brief</h2>
          </div>
          <p className="mt-1 text-sm text-slate-500">
            Generated from the analysis response. Review before sharing.
          </p>
        </div>
        <Badge tone="neutral">Draft</Badge>
      </div>

      <div
        aria-label="Draft format"
        className="mt-5 flex flex-wrap gap-1 rounded-lg bg-slate-100 p-1"
        role="group"
      >
        {formats.map((item) => (
          <button
            aria-pressed={format === item.key}
            className={`min-h-9 rounded-md px-3 text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700 ${
              format === item.key
                ? "bg-white text-slate-900 shadow-sm"
                : "text-slate-600 hover:text-slate-950"
            }`}
            key={item.key}
            onClick={() => setFormat(item.key)}
            type="button"
          >
            {item.label}
          </button>
        ))}
      </div>

      <pre className="mt-4 max-h-[28rem] overflow-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-4 font-sans text-sm leading-6 text-slate-700">
        {brief[format]}
      </pre>

      <div className="mt-4 flex justify-end">
        <Button
          icon={<Icon className="h-4 w-4" name="copy" />}
          onClick={copyBrief}
          type="button"
          variant="secondary"
        >
          Copy text
        </Button>
      </div>
      {notification && (
        <Toast
          message={notification.message}
          onDismiss={() => setNotification(null)}
          tone={notification.tone}
        />
      )}
    </Card>
  );
}
