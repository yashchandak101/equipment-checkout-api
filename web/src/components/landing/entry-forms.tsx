"use client";

import Link from "next/link";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Button, buttonClass } from "@/components/ui/button";
import { controlClass, Field, FormError, Input } from "@/components/ui/field";
import { cx } from "@/lib/cx";
import {
  confirmEmail,
  type FormState,
  forgotPassword,
  join,
  resetPassword,
  signIn,
  signUp,
} from "@/session/actions";
import { useForm } from "@/session/use-form";

export const PASSWORD_HINT = "At least 8 characters, and not a common password.";

const formClass = "flex flex-col gap-5";

type TextFieldProps = {
  label: string;
  name: string;
  type?: "text" | "email" | "password";
  autoComplete: string;
  hint?: string;
  minLength?: number;
  state: FormState;
};

export function TextField({ label, name, hint, state, ...rest }: TextFieldProps) {
  return (
    <Field label={label} hint={hint} error={state.fields?.[name]}>
      {(control) => <Input {...control} {...rest} name={name} required />}
    </Field>
  );
}

export function NewPasswordField({ label, state }: { label: string; state: FormState }) {
  return (
    <TextField
      label={label}
      name="password"
      type="password"
      autoComplete="new-password"
      minLength={8}
      hint={PASSWORD_HINT}
      state={state}
    />
  );
}

/** The second step comes after a right password, and the form still has that. */
function WithCode({ state, children }: { state: FormState; children: ReactNode }) {
  return (
    <>
      <div className={state.needsCode ? "hidden" : formClass}>{children}</div>
      {state.needsCode && <CodeField state={state} />}
    </>
  );
}

function CodeField({ state }: { state: FormState }) {
  const [hasNoPhone, setHasNoPhone] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  // biome-ignore lint/correctness/useExhaustiveDependencies: each answer is a new try.
  useEffect(() => {
    if (input.current) {
      input.current.value = "";
      input.current.focus();
    }
  }, [state, hasNoPhone]);
  return (
    <div className="flex flex-col items-start gap-3">
      <div className="w-full">
        <Field
          label={hasNoPhone ? "A recovery code" : "The code from your authenticator app"}
          hint={
            hasNoPhone
              ? "You got ten of them when you turned the second step on. Each one works once."
              : "Six digits, and there are new ones every 30 seconds."
          }
        >
          {(control) => (
            <input
              {...control}
              ref={input}
              name="code"
              required
              autoComplete={hasNoPhone ? "off" : "one-time-code"}
              inputMode={hasNoPhone ? "text" : "numeric"}
              autoCapitalize="characters"
              className={cx(controlClass, "figures")}
            />
          )}
        </Field>
      </div>
      <button
        type="button"
        onClick={() => setHasNoPhone(!hasNoPhone)}
        className="cursor-pointer font-semibold underline underline-offset-3"
      >
        {hasNoPhone ? "I have my phone" : "I don't have my phone"}
      </button>
    </div>
  );
}

export function SignInForm({ next }: { next: string }) {
  const { state, isPending, form } = useForm(signIn);
  return (
    <form {...form} className={formClass}>
      <input type="hidden" name="next" value={next} />
      <WithCode state={state}>
        <TextField label="Email" name="email" type="email" autoComplete="username" state={state} />
        <TextField
          label="Password"
          name="password"
          type="password"
          autoComplete="current-password"
          state={state}
        />
      </WithCode>
      <FormError>{state.message}</FormError>
      <Button type="submit" look="main" busy={isPending}>
        Sign in
      </Button>
    </form>
  );
}

export function SignUpForm() {
  const { state, isPending, form } = useForm(signUp);
  return (
    <form {...form} className={formClass}>
      <TextField
        label="Company name"
        name="company_name"
        autoComplete="organization"
        state={state}
      />
      <TextField label="Your name" name="full_name" autoComplete="name" state={state} />
      <TextField
        label="Work email"
        name="email"
        type="email"
        autoComplete="username"
        state={state}
      />
      <NewPasswordField label="Password" state={state} />
      <FormError>{state.message}</FormError>
      <Button type="submit" look="main" busy={isPending}>
        Create company
      </Button>
    </form>
  );
}

export function JoinForm({ token, hasAccount }: { token: string; hasAccount: boolean }) {
  const { state, isPending, form } = useForm(join);
  return (
    <form {...form} className={formClass}>
      <input type="hidden" name="token" value={token} />
      <WithCode state={state}>
        {hasAccount ? (
          <TextField
            label="Your password"
            name="password"
            type="password"
            autoComplete="current-password"
            hint="You already have an account with this email."
            state={state}
          />
        ) : (
          <NewPasswordField label="Choose a password" state={state} />
        )}
      </WithCode>
      <FormError>{state.message}</FormError>
      <Button type="submit" look="main" busy={isPending}>
        Join
      </Button>
    </form>
  );
}

export function ForgotPasswordForm() {
  const { state, isPending, form } = useForm(forgotPassword);
  if (state.isDone) {
    return (
      <p role="status" className="text-base">
        If there's an account with this email, a link is on its way. It works for an hour. Nothing
        there? Look in your spam folder too.
      </p>
    );
  }
  return (
    <form {...form} className={formClass}>
      <TextField label="Email" name="email" type="email" autoComplete="username" state={state} />
      <FormError>{state.message}</FormError>
      <Button type="submit" look="main" busy={isPending}>
        Send me a link
      </Button>
    </form>
  );
}

export function ResetPasswordForm({ token }: { token: string }) {
  const { state, isPending, form } = useForm(resetPassword);
  return (
    <form {...form} className={formClass}>
      <input type="hidden" name="token" value={token} />
      <NewPasswordField label="New password" state={state} />
      <FormError>{state.message ?? state.fields?.token}</FormError>
      <Button type="submit" look="main" busy={isPending}>
        Save the new password
      </Button>
    </form>
  );
}

/** A button, and not only the link. Programs that check emails for viruses open every link. */
export function ConfirmEmailForm({ token }: { token: string }) {
  const { state, isPending, form } = useForm(confirmEmail);
  if (state.isDone) {
    return (
      <div className="flex flex-col items-start gap-5">
        <p role="status" className="text-base">
          Thank you. Now you can invite your colleagues, and your customers get emails about their
          rentals.
        </p>
        <Link href="/board" className={buttonClass("main")}>
          Open Kitroom
        </Link>
      </div>
    );
  }
  return (
    <form {...form} className={formClass}>
      <input type="hidden" name="token" value={token} />
      <FormError>{state.message ?? state.fields?.token}</FormError>
      <Button type="submit" look="main" busy={isPending}>
        Yes, it's mine
      </Button>
    </form>
  );
}
