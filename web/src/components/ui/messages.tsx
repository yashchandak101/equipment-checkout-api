"use client";

import { Toast } from "@base-ui/react/toast";
import type { ReactNode } from "react";
import { messageOf } from "@/api/problem";
import { cx } from "@/lib/cx";
import { Cross } from "./icons";

const manager = Toast.createToastManager();

/** Says that something worked, in the same words as the button: "Return" makes "Returned". */
export function say(title: string, description?: string): void {
  manager.add({ title, description, timeout: 5000 });
}

export function sayProblem(error: unknown): void {
  // It stays until it's closed, because the person may be looking somewhere else.
  manager.add({ title: messageOf(error), type: "problem", priority: "high", timeout: 0 });
}

export function Messages({ children }: { children: ReactNode }) {
  return (
    <Toast.Provider toastManager={manager}>
      {children}
      <Toast.Portal>
        {/* On a phone, dialogs rise from the bottom, and a message would cover their buttons. */}
        <Toast.Viewport className="fixed inset-x-4 top-4 z-60 flex flex-col gap-2 sm:top-auto sm:right-6 sm:bottom-6 sm:left-auto sm:w-88">
          <List />
        </Toast.Viewport>
      </Toast.Portal>
    </Toast.Provider>
  );
}

function List() {
  const { toasts } = Toast.useToastManager();
  return toasts.map((toast) => (
    <Toast.Root
      key={toast.id}
      toast={toast}
      className={cx(
        "rounded-md px-4 py-3 text-white shadow-[0_6px_24px_-6px_rgb(9_38_35/60%)] transition-[translate,opacity]",
        "data-ending-style:-translate-y-3 data-ending-style:opacity-0 data-starting-style:-translate-y-3 data-starting-style:opacity-0",
        "sm:data-ending-style:translate-y-3 sm:data-starting-style:translate-y-3",
        toast.type === "problem" ? "bg-late-ink" : "bg-ink",
      )}
    >
      <Toast.Content className="flex items-start justify-between gap-3">
        <div>
          <Toast.Title className="font-semibold" />
          <Toast.Description className="text-xs opacity-85" />
        </div>
        <Toast.Close aria-label="Close" className="-mt-0.5 -mr-1.5 cursor-pointer rounded-sm p-1">
          <Cross />
        </Toast.Close>
      </Toast.Content>
    </Toast.Root>
  ));
}
