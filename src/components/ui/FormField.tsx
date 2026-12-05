import type { ReactNode } from "react";

interface FormFieldProps {
  id: string;
  label: string;
  hint?: string;
  required?: boolean;
  children: ReactNode;
}

export function FormField({
  id,
  label,
  hint,
  required = false,
  children,
}: FormFieldProps) {
  return (
    <div className="space-y-2">
      <label className="block text-sm font-semibold text-slate-800" htmlFor={id}>
        {label}
        {required && (
          <span aria-hidden="true" className="ml-1 text-rose-600">
            *
          </span>
        )}
      </label>
      {children}
      {hint && (
        <p className="text-sm leading-5 text-slate-500" id={`${id}-hint`}>
          {hint}
        </p>
      )}
    </div>
  );
}

export const inputStyles =
  "block w-full rounded-lg border border-slate-300 bg-white px-3.5 py-3 text-sm text-slate-900 shadow-sm outline-none transition placeholder:text-slate-500 hover:border-slate-400 focus:border-sky-700 focus:ring-4 focus:ring-sky-700/10 disabled:cursor-not-allowed disabled:bg-slate-50";
