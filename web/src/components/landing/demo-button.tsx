"use client";

import { useActionState } from "react";
import { Button } from "@/components/ui/button";
import { openDemo } from "@/session/actions";

export function DemoButton() {
  const [state, open, isPending] = useActionState(openDemo, {});
  return (
    <form action={open}>
      <Button type="submit" look="main" busy={isPending} className="min-h-12 px-6 text-base">
        {isPending ? "Setting up your company" : "Open a demo company"}
      </Button>
      {state.message && (
        <p role="alert" className="mt-3 font-semibold text-tape">
          {state.message}
        </p>
      )}
    </form>
  );
}
