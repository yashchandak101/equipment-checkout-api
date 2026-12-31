"use client";

import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { useHere } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, Input } from "@/components/ui/field";
import { sayProblem } from "@/components/ui/messages";
import { Section } from "@/components/ui/page";

export function PaymentSection() {
  const { isDemo } = useHere();
  const { data: account } = useQuery(queries.paymentAccount());
  const [open, setOpen] = useState<"connect" | "disconnect" | null>(null);
  const disconnect = useChange({
    run: () => unwrap(api.DELETE("/api/v1/payment-account/")),
    success: () => "Disconnected Razorpay.",
    onDone: () => setOpen(null),
    onError: sayProblem,
  });
  return (
    <Section
      title="Payments"
      about="Customers pay straight into your own Razorpay account. Kitroom never holds the money."
      action={
        !isDemo && (
          <Button onClick={() => setOpen("connect")}>
            {account?.is_connected ? "Change the keys" : "Connect Razorpay"}
          </Button>
        )
      }
    >
      {isDemo ? (
        <p className="text-soft">
          Demo companies use a practice bank. Everything works the same, but no real money moves.
        </p>
      ) : account?.is_connected ? (
        <div className="flex flex-col items-start gap-4">
          <p>
            Connected with the key <span className="tag-text">{account.key_id}</span>
          </p>
          <WebhookAddress url={account.webhook_url} />
          <Button size="small" onClick={() => setOpen("disconnect")}>
            Disconnect
          </Button>
        </div>
      ) : (
        <p className="text-soft">Nobody can rent from your shop until you connect an account.</p>
      )}
      <Dialog
        open={open === "connect"}
        onOpenChange={(isOpen) => setOpen(isOpen ? "connect" : null)}
        title="Connect Razorpay"
        description="You find the keys at Razorpay, under Account and settings."
      >
        {account && <KeysForm account={account} onClose={() => setOpen(null)} />}
      </Dialog>
      <Dialog
        open={open === "disconnect"}
        onOpenChange={(isOpen) => setOpen(isOpen ? "disconnect" : null)}
        title="Disconnect Razorpay?"
        description="Nobody can rent from your shop then. Refunds that are still on their way stop until you connect it again."
      >
        <DialogButtons>
          <Button onClick={() => setOpen(null)}>Keep it</Button>
          <Button look="danger" busy={disconnect.isPending} onClick={() => disconnect.mutate({})}>
            Disconnect
          </Button>
        </DialogButtons>
      </Dialog>
    </Section>
  );
}

function WebhookAddress({ url }: { url: string }) {
  return (
    <div className="w-full max-w-xl">
      <Field
        label="Webhook address"
        hint="Add it at Razorpay for payment.captured, so you hear about payments from people who close the page too early."
      >
        {(control) => (
          <Input {...control} readOnly value={url} onFocus={(event) => event.target.select()} />
        )}
      </Field>
    </div>
  );
}

type FormProps = { account: Schemas["PaymentAccount"]; onClose: () => void };

function KeysForm({ account, onClose }: FormProps) {
  const connect = useChange({
    run: (body: Schemas["PaymentAccountInputRequest"]) =>
      unwrap(api.PUT("/api/v1/payment-account/", { body })),
    success: () => "Connected Razorpay.",
    onDone: onClose,
  });
  const problems = connect.error instanceof ApiError ? connect.error.fields : {};
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = (name: string) => String(form.get(name) ?? "").trim();
    connect.mutate({
      key_id: read("key_id"),
      key_secret: read("key_secret"),
      webhook_secret: read("webhook_secret"),
    });
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-5" autoComplete="off">
      <Field label="Key ID" error={problems.key_id && "It starts with rzp_test_ or rzp_live_."}>
        {(control) => (
          <Input {...control} name="key_id" required placeholder="rzp_test_" autoComplete="off" />
        )}
      </Field>
      <Field label="Key secret" error={problems.key_secret}>
        {(control) => (
          <Input
            {...control}
            name="key_secret"
            type="password"
            required
            autoComplete="new-password"
          />
        )}
      </Field>
      <WebhookAddress url={account.webhook_url} />
      <Field
        label="Webhook secret"
        hint="Make one up, and enter the same one at Razorpay."
        error={problems.webhook_secret}
      >
        {(control) => (
          <Input
            {...control}
            name="webhook_secret"
            type="password"
            required
            autoComplete="new-password"
          />
        )}
      </Field>
      <p className="text-soft">
        Both secrets are encrypted before they're saved, and never shown again.
      </p>
      <FormError>
        {connect.isError && Object.keys(problems).length === 0 && messageOf(connect.error)}
      </FormError>
      <DialogButtons>
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" look="main" busy={connect.isPending}>
          Connect
        </Button>
      </DialogButtons>
    </form>
  );
}
