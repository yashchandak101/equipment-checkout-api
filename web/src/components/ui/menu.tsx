"use client";

import { Menu as Base } from "@base-ui/react/menu";
import type { ComponentProps, ReactNode } from "react";
import { cx } from "@/lib/cx";

type Props = {
  trigger: ReactNode;
  label?: string;
  triggerClassName: string;
  side?: ComponentProps<typeof Base.Positioner>["side"];
  align?: ComponentProps<typeof Base.Positioner>["align"];
  children: ReactNode;
};

export function Menu({ trigger, label, triggerClassName, side, align, children }: Props) {
  return (
    <Base.Root>
      <Base.Trigger aria-label={label} className={cx("cursor-pointer", triggerClassName)}>
        {trigger}
      </Base.Trigger>
      <Base.Portal>
        <Base.Positioner
          side={side ?? "bottom"}
          align={align ?? "end"}
          sideOffset={6}
          className="z-50"
        >
          <Base.Popup className="min-w-52 rounded-md bg-paper py-1.5 shadow-[0_6px_24px_-6px_rgb(9_38_35/45%)] ring-1 ring-[#9fb2ac] outline-none">
            {children}
          </Base.Popup>
        </Base.Positioner>
      </Base.Portal>
    </Base.Root>
  );
}

const itemClass =
  "flex w-full cursor-pointer items-center justify-between gap-6 px-3.5 py-2 text-left outline-none select-none data-highlighted:bg-bench";

export function MenuItem({ className, ...rest }: ComponentProps<typeof Base.Item>) {
  return <Base.Item {...rest} className={cx(itemClass, className as string)} />;
}

export function MenuHeading({ children }: { children: ReactNode }) {
  return <div className="px-3.5 pt-1.5 pb-1 text-xs text-soft">{children}</div>;
}

export function MenuLine() {
  return <Base.Separator className="my-1.5 h-px bg-rule" />;
}
