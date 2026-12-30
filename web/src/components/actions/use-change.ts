"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import { reloadEverything } from "@/components/shell/live-updates";
import { say } from "@/components/ui/messages";

type Options<Input, Output> = {
  /** The key makes it safe to send the same request twice. The API answers both the same. */
  run: (input: Input, key: string) => Promise<Output>;
  /** What to say when it worked. */
  success?: (output: Output, input: Input) => string;
  onDone?: (output: Output) => void;
  /** Only for changes without a form. A form shows the problem itself. */
  onError?: (error: unknown) => void;
};

/** Every change goes through here: it's sent once, reported, and then the screens reload. */
export function useChange<Input, Output>(options: Options<Input, Output>) {
  const { run, success, onDone, onError } = options;
  const cache = useQueryClient();
  const last = useRef({ input: "", key: "" });
  return useMutation({
    mutationFn: (input: Input) => {
      // Trying again after a lost connection repeats the key. A different request gets its own.
      const written = JSON.stringify(input);
      if (last.current.input !== written) {
        last.current = { input: written, key: newKey() };
      }
      return run(input, last.current.key);
    },
    onSuccess: (output, input) => {
      last.current = { input: "", key: "" };
      void reloadEverything(cache);
      if (success) {
        say(success(output, input));
      }
      onDone?.(output);
    },
    onError,
  });
}

/** Like crypto.randomUUID(), which phones on a plain http:// address don't have. */
function newKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}
