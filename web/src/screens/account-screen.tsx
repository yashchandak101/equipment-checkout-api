"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { TurnOffDialog, TurnOnDialog } from "@/components/actions/second-step-dialogs";
import { useChange } from "@/components/actions/use-change";
import { NewPasswordField, TextField } from "@/components/landing/entry-forms";
import { useHere } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/field";
import { say, sayProblem } from "@/components/ui/messages";
import { Nothing, PageHeader, Section } from "@/components/ui/page";
import { changePassword, signOutEverywhere } from "@/session/actions";
import { useForm } from "@/session/use-form";

export function AccountScreen() {
  const { me } = useHere();
  const { data: login } = useQuery(queries.login());
  return (
    <>
      <PageHeader
        title="Your account"
        lead={
          me.companies.length > 1
            ? `You sign in with ${me.email}, for all of your companies.`
            : `You sign in with ${me.email}.`
        }
      />
      {login?.has_password === false ? (
        <Nothing>
          People in a demo don't have a password, because nobody else can open it. In a company of
          your own, this is where you change it, and where you turn on a second step for signing in.
        </Nothing>
      ) : (
        <>
          <PasswordSection />
          {login && <SecondStepSection login={login} />}
          <DevicesSection />
        </>
      )}
    </>
  );
}

function PasswordSection() {
  const { state, isPending, form } = useForm(changePassword);
  const element = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (state.isDone) {
      element.current?.reset();
      say("Saved your new password.", "Everyone else who was signed in is signed out.");
    }
  }, [state]);
  return (
    <Section
      title="Password"
      about="A new one signs out everyone else who uses your account right now."
    >
      <form {...form} ref={element} className="flex max-w-md flex-col gap-5">
        <TextField
          label="Your password now"
          name="current"
          type="password"
          autoComplete="current-password"
          state={state}
        />
        <NewPasswordField label="New password" state={state} />
        <FormError>{state.message}</FormError>
        <div>
          <Button type="submit" busy={isPending}>
            Save the new password
          </Button>
        </div>
      </form>
    </Section>
  );
}

function SecondStepSection({ login }: { login: Schemas["Login"] }) {
  const [secret, setSecret] = useState<Schemas["SecondStep"] | null>(null);
  const [isStopping, setIsStopping] = useState(false);
  const start = useChange({
    run: () => unwrap(api.POST("/api/v1/me/second-step/")),
    onDone: setSecret,
    onError: sayProblem,
  });
  const left = login.recovery_codes_left;
  return (
    <Section
      title="Second step"
      about="With it, a stolen password isn't enough. Signing in also needs a code from your phone."
    >
      <div className="flex max-w-md flex-col items-start gap-4">
        {login.has_second_step ? (
          <>
            <p>
              <strong>It's on.</strong> You have{" "}
              {left === 1 ? "1 recovery code" : `${left} recovery codes`} left.
              {left < 4 && " For ten new ones, turn it off and on again."}
            </p>
            <Button onClick={() => setIsStopping(true)}>Turn it off</Button>
          </>
        ) : (
          <>
            <p>
              <strong>It's off.</strong> Whoever knows your password can sign in as you.
            </p>
            <Button busy={start.isPending} onClick={() => start.mutate(undefined)}>
              Turn it on
            </Button>
          </>
        )}
      </div>
      <TurnOnDialog secret={secret} onClose={() => setSecret(null)} />
      <TurnOffDialog open={isStopping} onClose={() => setIsStopping(false)} />
    </Section>
  );
}

function DevicesSection() {
  const { state, isPending, form } = useForm(signOutEverywhere);
  useEffect(() => {
    if (state.isDone) {
      say("Signed out everywhere else.");
    }
  }, [state]);
  return (
    <Section title="Other devices" about="For a lost phone, or a computer that isn't yours.">
      <form {...form} className="flex flex-col items-start gap-4">
        <FormError>{state.message}</FormError>
        <Button type="submit" busy={isPending}>
          Sign out everywhere else
        </Button>
      </form>
    </Section>
  );
}
