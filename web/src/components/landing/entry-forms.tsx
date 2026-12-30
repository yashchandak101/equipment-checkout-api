"use client";

import { type ComponentProps, useActionState } from "react";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/field";
import { type FormState, join, signIn, signUp } from "@/session/actions";

type Action = (state: FormState, form: FormData) => Promise<FormState>;

function useForm(action: Action) {
  const [state, submit, isPending] = useActionState(action, {});
  /** React empties a form after it's sent. This keeps what was typed when it's refused. */
  const field = (name: string, props: ComponentProps<"input">) => ({
    name,
    required: true,
    ...props,
  });
  return { state, submit, isPending, field };
}

const PASSWORD_HINT = "At least 8 characters, and not a common password.";

export function SignInForm({ next }: { next: string }) {
  const { state, submit, isPending, field } = useForm(signIn);
  return (
    <form action={submit} className="flex flex-col gap-5">
      <input type="hidden" name="next" value={next} />
      <Field label="Email" error={state.fields?.email}>
        {(control) => (
          <Input {...control} {...field("email", { type: "email", autoComplete: "username" })} />
        )}
      </Field>
      <Field label="Password" error={state.fields?.password}>
        {(control) => (
          <Input
            {...control}
            {...field("password", { type: "password", autoComplete: "current-password" })}
          />
        )}
      </Field>
      <FormError>{state.message}</FormError>
      <Button type="submit" look="main" busy={isPending}>
        Sign in
      </Button>
    </form>
  );
}

export function SignUpForm() {
  const { state, submit, isPending, field } = useForm(signUp);
  return (
    <form action={submit} className="flex flex-col gap-5">
      <Field label="Company name" error={state.fields?.company_name}>
        {(control) => (
          <Input {...control} {...field("company_name", { autoComplete: "organization" })} />
        )}
      </Field>
      <Field label="Your name" error={state.fields?.full_name}>
        {(control) => <Input {...control} {...field("full_name", { autoComplete: "name" })} />}
      </Field>
      <Field label="Work email" error={state.fields?.email}>
        {(control) => (
          <Input {...control} {...field("email", { type: "email", autoComplete: "username" })} />
        )}
      </Field>
      <Field label="Password" hint={PASSWORD_HINT} error={state.fields?.password}>
        {(control) => (
          <Input
            {...control}
            {...field("password", { type: "password", autoComplete: "new-password", minLength: 8 })}
          />
        )}
      </Field>
      <FormError>{state.message}</FormError>
      <Button type="submit" look="main" busy={isPending}>
        Create company
      </Button>
    </form>
  );
}

export function JoinForm({ token, hasAccount }: { token: string; hasAccount: boolean }) {
  const { state, submit, isPending, field } = useForm(join);
  return (
    <form action={submit} className="flex flex-col gap-5">
      <input type="hidden" name="token" value={token} />
      <Field
        label={hasAccount ? "Your password" : "Choose a password"}
        hint={hasAccount ? "You already have an account with this email." : PASSWORD_HINT}
        error={state.fields?.password}
      >
        {(control) => (
          <Input
            {...control}
            {...field("password", {
              type: "password",
              autoComplete: hasAccount ? "current-password" : "new-password",
            })}
          />
        )}
      </Field>
      <FormError>{state.message}</FormError>
      <Button type="submit" look="main" busy={isPending}>
        Join
      </Button>
    </form>
  );
}
