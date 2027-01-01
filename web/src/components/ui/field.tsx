"use client";

import { type ComponentProps, type ReactNode, useId } from "react";
import { cx } from "@/lib/cx";
import { useEarlyChanges } from "./early";

type ControlProps = {
  id: string;
  "aria-describedby": string | undefined;
  "aria-invalid": boolean | undefined;
};

type Props = {
  label: ReactNode;
  hint?: ReactNode;
  error?: string | undefined;
  children: (control: ControlProps) => ReactNode;
};

/** Connects a label, a hint and an error to one control, also for screen readers. */
export function Field({ label, hint, error, children }: Props) {
  const id = useId();
  const described = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ");
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="font-semibold">
        {label}
      </label>
      {children({
        id,
        "aria-describedby": described || undefined,
        "aria-invalid": error ? true : undefined,
      })}
      {hint && (
        <p id={`${id}-hint`} className="text-xs text-soft">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="text-xs font-semibold text-late-ink">
          {error}
        </p>
      )}
    </div>
  );
}

export const controlClass = cx(
  // Phones zoom in on fields with text smaller than 16 pixels.
  "min-h-10 w-full rounded-md bg-paper px-3 text-base ring-1 ring-inset ring-[#8fa49d] sm:text-sm",
  "placeholder:text-[#6f8781] focus:outline-2 focus:-outline-offset-1 focus:outline-ink",
  "aria-invalid:ring-2 aria-invalid:ring-late-ink disabled:bg-bench disabled:text-soft",
);

export function Input({ className, ...rest }: ComponentProps<"input">) {
  const early = useEarlyChanges<HTMLInputElement>();
  return <input ref={early} {...rest} className={cx(controlClass, className)} />;
}

export function TextArea({ className, ...rest }: ComponentProps<"textarea">) {
  const early = useEarlyChanges<HTMLTextAreaElement>();
  return (
    <textarea ref={early} rows={3} {...rest} className={cx(controlClass, "py-2", className)} />
  );
}

export function Select({ className, children, ...rest }: ComponentProps<"select">) {
  const early = useEarlyChanges<HTMLSelectElement>();
  return (
    <select ref={early} {...rest} className={cx(controlClass, "cursor-pointer pr-8", className)}>
      {children}
    </select>
  );
}

export function Checkbox({ label, ...rest }: ComponentProps<"input"> & { label: ReactNode }) {
  return (
    <label className="flex cursor-pointer items-start gap-2.5">
      <input type="checkbox" {...rest} className="mt-[0.2rem] size-4.5 shrink-0 accent-wall" />
      <span>{label}</span>
    </label>
  );
}

/** For errors that aren't about one field. */
export function FormError({ children }: { children: ReactNode }) {
  return children ? (
    <p role="alert" className="rounded-md bg-late-wash px-3.5 py-2.5 font-semibold text-late-ink">
      {children}
    </p>
  ) : null;
}
