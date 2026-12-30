import type { ComponentProps } from "react";
import { cx } from "@/lib/cx";

const LOOKS = {
  /** The one thing that most people came to the page for. */
  main: "bg-tape text-ink hover:bg-tape-deep",
  plain: "bg-paper text-ink ring-1 ring-inset ring-[#9fb2ac] hover:bg-bench",
  quiet: "text-ink underline-offset-4 hover:underline",
  danger: "bg-late-ink text-white hover:bg-[#8b2a10]",
  onWall: "text-enamel ring-1 ring-inset ring-enamel/45 hover:bg-enamel/10",
};

export type Look = keyof typeof LOOKS;

export function buttonClass(look: Look = "plain", size: "small" | "normal" = "normal"): string {
  return cx(
    "inline-flex shrink-0 items-center justify-center gap-2 rounded-md font-semibold whitespace-nowrap",
    "cursor-pointer transition-colors disabled:cursor-default disabled:opacity-55",
    size === "small" ? "min-h-8 px-3 text-xs" : "min-h-10 px-4 text-sm",
    look === "quiet" && "px-1",
    LOOKS[look],
  );
}

type Props = ComponentProps<"button"> & {
  look?: Look;
  size?: "small" | "normal";
  /** Shows that the click worked and stops a second one. */
  busy?: boolean;
};

export function Button({ look, size, busy, className, disabled, ...rest }: Props) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={cx(buttonClass(look, size), busy && "animate-pulse", className)}
    />
  );
}
