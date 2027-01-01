import type { ReactNode } from "react";
import { cx } from "@/lib/cx";

type Props = { label: string; className?: string | undefined; children: ReactNode };

/** Can be wider than the screen. A finger pushes it to the side, and so do the arrow keys. */
export function Sideways({ label, className, children }: Props) {
  return (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: otherwise the arrow keys can't get there.
    <section aria-label={label} tabIndex={0} className={cx("overflow-x-auto", className)}>
      {children}
    </section>
  );
}
