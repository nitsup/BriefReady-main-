import type { ReactNode } from "react";
import { Icon } from "./Icon";

interface NoticeProps {
  title: string;
  children: ReactNode;
  tone?: "information" | "warning";
}

export function Notice({
  title,
  children,
  tone = "information",
}: NoticeProps) {
  const isWarning = tone === "warning";

  return (
    <aside
      aria-label={title}
      className={`flex items-start gap-3 rounded-lg border px-4 py-3 ${
        isWarning
          ? "border-amber-200 bg-amber-50/80 text-amber-950"
          : "border-sky-200 bg-sky-50/80 text-sky-950"
      }`}
    >
      <Icon
        className="mt-0.5 h-4 w-4 shrink-0"
        name={isWarning ? "alert" : "info"}
      />
      <div>
        <p className="text-sm font-semibold">{title}</p>
        <div className="mt-1 text-sm leading-5 opacity-90">{children}</div>
      </div>
    </aside>
  );
}
