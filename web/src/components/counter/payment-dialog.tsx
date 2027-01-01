"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { FormError } from "@/components/ui/field";
import { rupees, toField } from "@/lib/money";
import { amountOf, PaymentFields } from "./payment-fields";

type Rental = Schemas["RentalDetail"];
type Props = { rental: Rental; open: boolean; onClose: () => void };

export function PaymentDialog({ rental, open, onClose }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title={`${rental.customer_name} pays`}
      description={`${rupees(rental.owed)} is open. It's fine if they only pay a part of it now.`}
    >
      <PaymentForm rental={rental} onClose={onClose} />
    </Dialog>
  );
}

function PaymentForm({ rental, onClose }: Omit<Props, "open">) {
  const [draft, setDraft] = useState({
    amount: toField(rental.owed),
    provider: "cash" as Schemas["ByHand"],
    note: "",
  });
  const amount = amountOf(draft, rental.owed);
  const take = useChange({
    run: (body: Schemas["PaymentByHandInputRequest"], key) =>
      unwrap(
        api.POST("/api/v1/rentals/{reference}/payments/", {
          params: {
            path: { reference: rental.reference },
            header: { "Idempotency-Key": key },
          },
          body,
        }),
      ),
    success: ({ owed }, { amount }) =>
      owed > 0
        ? `Took ${rupees(amount)}. ${rupees(owed)} is still open.`
        : `Took ${rupees(amount)}. Everything is paid.`,
    onDone: onClose,
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (amount !== null) {
      take.mutate({ amount, provider: draft.provider, note: draft.note.trim() });
    }
  };
  return (
    <form onSubmit={submit}>
      <PaymentFields
        draft={draft}
        onChange={setDraft}
        owed={rental.owed}
        about={`Rental ${rental.reference}`}
      />
      <FormError>{take.isError && messageOf(take.error)}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Not now</Button>
        <Button type="submit" look="main" busy={take.isPending} disabled={amount === null}>
          {amount === null ? "I have it" : `I have ${rupees(amount)}`}
        </Button>
      </DialogButtons>
    </form>
  );
}
