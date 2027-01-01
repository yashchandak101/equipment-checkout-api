"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { Button, buttonClass } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, Input } from "@/components/ui/field";
import { QrCode } from "@/components/ui/qr-code";
import { cx } from "@/lib/cx";
import { useChange } from "./use-change";

type TurnOnProps = {
  /** Null while it's closed. A new one comes with every opening, and an old one is worth nothing. */
  secret: Schemas["SecondStep"] | null;
  onClose: () => void;
};

export function TurnOnDialog({ secret, onClose }: TurnOnProps) {
  const [codes, setCodes] = useState<string[]>([]);
  const close = () => {
    onClose();
    setCodes([]);
  };
  return (
    <Dialog
      open={secret !== null}
      onOpenChange={close}
      title={codes.length > 0 ? "For when you lose your phone" : "Turn on the second step"}
      description={
        codes.length > 0
          ? "Each of these works once instead of a code from the app. Keep them where your phone isn't. They aren't shown again."
          : "You need an app that makes codes, such as Google Authenticator, Microsoft Authenticator or 1Password."
      }
    >
      {codes.length > 0 ? (
        <RecoveryCodes codes={codes} onClose={close} />
      ) : (
        secret && <Connect secret={secret} onConnected={setCodes} />
      )}
    </Dialog>
  );
}

type ConnectProps = {
  secret: Schemas["SecondStep"];
  onConnected: (recoveryCodes: string[]) => void;
};

function Connect({ secret, onConnected }: ConnectProps) {
  const [code, setCode] = useState("");
  const confirm = useChange({
    run: (body: Schemas["CodeInputRequest"]) =>
      unwrap(api.POST("/api/v1/me/second-step/confirm/", { body })),
    onDone: (answer) => onConnected(answer.recovery_codes),
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    confirm.mutate({ code });
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <div className="flex flex-col items-center gap-3 sm:flex-row sm:items-start sm:gap-6">
        <div className="size-44 shrink-0 rounded-md bg-white ring-1 ring-rule ring-inset">
          <QrCode text={secret.link} label="The code for your app" className="size-44" />
        </div>
        <div className="flex flex-col gap-3">
          <p>Add an account in the app, and scan this code with it.</p>
          <p className="sm:hidden">
            <a href={secret.link} className={buttonClass("plain", "small")}>
              Open the app on this phone
            </a>
          </p>
          <p className="text-xs text-soft">
            Can't scan it? Type this key instead:
            <span className="tag-text mt-1 block text-ink">{inGroups(secret.secret)}</span>
          </p>
        </div>
      </div>
      <Field label="The code that the app shows now">
        {(control) => (
          <Input
            {...control}
            value={code}
            onChange={(event) => setCode(event.target.value)}
            required
            autoComplete="one-time-code"
            inputMode="numeric"
            className="figures max-w-40"
          />
        )}
      </Field>
      <FormError>{confirm.isError && messageOf(confirm.error)}</FormError>
      <DialogButtons>
        <Button type="submit" look="main" busy={confirm.isPending}>
          Turn it on
        </Button>
      </DialogButtons>
    </form>
  );
}

/** Nobody types 32 letters without losing their place. */
function inGroups(secret: string): string {
  return secret.match(/.{1,4}/g)?.join(" ") ?? secret;
}

function RecoveryCodes({ codes, onClose }: { codes: string[]; onClose: () => void }) {
  const [isCopied, setIsCopied] = useState(false);
  const asText = `Recovery codes for Kitroom. Each one works once.\n\n${codes.join("\n")}\n`;
  return (
    <>
      <ul className="figures grid gap-x-6 gap-y-1.5 rounded-md bg-bench p-4 sm:grid-cols-2">
        {codes.map((code) => (
          <li key={code} className="tag-text">
            {code}
          </li>
        ))}
      </ul>
      <DialogButtons>
        <Button
          onClick={async () => {
            await navigator.clipboard.writeText(asText);
            setIsCopied(true);
          }}
        >
          {isCopied ? "Copied" : "Copy"}
        </Button>
        <a
          href={`data:text/plain;charset=utf-8,${encodeURIComponent(asText)}`}
          download="Kitroom recovery codes.txt"
          className={cx(buttonClass(), "no-underline")}
        >
          Save as a file
        </a>
        <Button look="main" onClick={onClose}>
          I have them
        </Button>
      </DialogButtons>
    </>
  );
}

export function TurnOffDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog
      open={open}
      onOpenChange={onClose}
      title="Turn off the second step"
      description="Your password is enough to sign in then, for you and for anyone else who knows it."
    >
      <TurnOffForm onClose={onClose} />
    </Dialog>
  );
}

function TurnOffForm({ onClose }: { onClose: () => void }) {
  const [password, setPassword] = useState("");
  const stop = useChange({
    run: (body: Schemas["PasswordInputRequest"]) =>
      unwrap(api.POST("/api/v1/me/second-step/stop/", { body })),
    success: () => "The second step is off.",
    onDone: onClose,
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    stop.mutate({ password });
  }
  return (
    <form onSubmit={submit}>
      <Field label="Your password">
        {(control) => (
          <Input
            {...control}
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        )}
      </Field>
      <div className="mt-5">
        <FormError>{stop.isError && messageOf(stop.error)}</FormError>
      </div>
      <DialogButtons>
        <Button onClick={onClose}>Keep it on</Button>
        <Button type="submit" look="danger" busy={stop.isPending}>
          Turn it off
        </Button>
      </DialogButtons>
    </form>
  );
}
