import { useEffect, useRef, type ReactNode } from "react";
import { Button } from "./Button";
import { Icon } from "./Icon";

interface DialogProps {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
}

export function Dialog({ open, title, onClose, children }: DialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) {
      return;
    }

    if (open && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  return (
    <dialog
      aria-labelledby="dialog-title"
      className="m-auto w-[min(32rem,calc(100%-2rem))] rounded-2xl border border-slate-200 bg-white p-0 text-slate-900 shadow-2xl backdrop:bg-slate-950/40"
      onClose={onClose}
      ref={dialogRef}
    >
      <div className="flex items-start justify-between gap-6 border-b border-slate-100 px-6 py-5">
        <h2 className="text-lg font-semibold tracking-tight" id="dialog-title">
          {title}
        </h2>
        <Button
          aria-label="Close dialog"
          className="h-9 min-h-9 w-9 px-0"
          onClick={onClose}
          type="button"
          variant="ghost"
        >
          <Icon className="h-5 w-5" name="close" />
        </Button>
      </div>
      <div className="px-6 py-5">{children}</div>
    </dialog>
  );
}
