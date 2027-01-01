"use client";

import { type FormEvent, startTransition, useActionState } from "react";
import type { FormState } from "./actions";

/**
 * A form that this site's own server handles, because its answer goes into cookies.
 *
 * React empties a form after its action. Sending it from here keeps what was typed, for when it's
 * refused, or when only a code is missing.
 */
export function useForm(action: (state: FormState, form: FormData) => Promise<FormState>) {
  const [state, submit, isPending] = useActionState(action, {});
  const send = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const typed = new FormData(event.currentTarget);
    startTransition(() => submit(typed));
  };
  return { state, isPending, form: { action: submit, onSubmit: send } };
}
