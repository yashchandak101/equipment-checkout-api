"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Choices } from "@/components/ui/choices";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { FormError } from "@/components/ui/field";
import { rupees } from "@/lib/money";
import { type ByHand, WAYS } from "./payment-fields";

type Rental = Schemas["RentalDetail"];
type Refund = Rental["payments"][number]["refunds"][number];
/** Empty means that what they paid online goes back by itself, and the rest waits for someone. */
export type PaysBack = ByHand | "";

/** The likely answer: back the way that it came. */
export function usualWay(rental: Rental): PaysBack {
  const last = rental.payments.find(({ status }) => status === "PAID");
  return last?.is_by_hand ? (last.provider as ByHand) : "";
}

type PayBackProps = {
  rental: Rental;
  amount: number;
  value: PaysBack;
  onChange: (value: PaysBack) => void;
};

export function PayBackChoice({ rental, amount, value, onChange }: PayBackProps) {
  const paid = rental.payments.filter(({ status }) => status === "PAID");
  const isOnline = paid.length > 0 && paid.every(({ is_by_hand }) => !is_by_hand);
  return (
    <div>
      <p className="mb-2 font-semibold">How do you give {rupees(amount)} back?</p>
      <Choices<PaysBack>
        label="How you pay back"
        value={value}
        onChange={onChange}
        choices={[{ value: "", name: isOnline ? "The way they paid" : "Later" }, ...WAYS]}
      />
      <p className="text-soft">
        {value === ""
          ? isOnline
            ? "It goes back by itself, and takes a few days to arrive."
            : "The rental says that it's still to be paid back, until you do it."
          : "Give it to them now. The books count it as done."}
      </p>
    </div>
  );
}

type DialogProps = { rental: Rental; refund: Refund | null; onClose: () => void };

/** For money that nobody could send: cash, or something that the bank refused. */
export function RefundDialog({ rental, refund, onClose }: DialogProps) {
  return (
    <Dialog
      open={refund !== null}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title={`Give ${refund ? rupees(refund.amount) : ""} back`}
      description={`${rental.customer_name} is waiting for it.`}
    >
      {refund && <RefundForm rental={rental} refund={refund} onClose={onClose} />}
    </Dialog>
  );
}

function RefundForm({ rental, refund, onClose }: DialogProps & { refund: Refund }) {
  const [provider, setProvider] = useState<ByHand>("cash");
  const done = useChange({
    run: (body: Schemas["PaidBackInputRequest"]) =>
      unwrap(
        api.POST("/api/v1/rentals/{reference}/refunds/{refund}/done/", {
          params: { path: { reference: rental.reference, refund: refund.id } },
          body,
        }),
      ),
    success: () => `Gave ${rupees(refund.amount)} back.`,
    onDone: onClose,
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    done.mutate({ provider });
  };
  return (
    <form onSubmit={submit}>
      <Choices label="How you pay back" value={provider} onChange={setProvider} choices={WAYS} />
      <FormError>{done.isError && messageOf(done.error)}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Not now</Button>
        <Button type="submit" look="main" busy={done.isPending}>
          They have it
        </Button>
      </DialogButtons>
    </form>
  );
}
