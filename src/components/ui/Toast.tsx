import { Icon } from "./Icon";

interface ToastProps {
  message: string;
  tone: "success" | "error";
  onDismiss: () => void;
}

export function Toast({ message, tone, onDismiss }: ToastProps) {
  const isError = tone === "error";

  return (
    <div
      aria-live={isError ? "assertive" : "polite"}
      className={`fixed bottom-20 right-4 z-50 flex max-w-sm items-start gap-3 rounded-xl border px-4 py-3 shadow-lg md:bottom-6 ${
        isError
          ? "border-rose-200 bg-white text-rose-800"
          : "border-emerald-200 bg-white text-emerald-800"
      }`}
      role={isError ? "alert" : "status"}
    >
      <Icon
        className="mt-0.5 h-5 w-5 shrink-0"
        name={isError ? "alert" : "check"}
      />
      <p className="flex-1 text-sm leading-5">{message}</p>
      <button
        aria-label="Dismiss notification"
        className="rounded p-1 text-slate-500 hover:bg-slate-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700"
        onClick={onDismiss}
        type="button"
      >
        <Icon className="h-4 w-4" name="close" />
      </button>
    </div>
  );
}
