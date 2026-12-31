"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { AmountRow } from "@/components/shop/amounts";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, Input } from "@/components/ui/field";
import { rupees, toPaise } from "@/lib/money";

type Rental = Schemas["RentalDetail"];
type Props = { rental: Rental; open: boolean; onClose: () => void };

const GST = 0.18;

export function CloseRentalDialog({ rental, open, onClose }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title="Is everything in order?"
      description="Fees come out of the deposit. The rest goes back to the customer right away."
    >
      <CloseForm rental={rental} onClose={onClose} />
    </Dialog>
  );
}

function CloseForm({ rental, onClose }: Omit<Props, "open">) {
  const [damage, setDamage] = useState("");
  const damageFee = damage.trim() ? toPaise(damage) : 0;
  const isTaxed = rental.cgst + rental.igst > 0;
  const lateFee = rental.late_fee + (isTaxed ? Math.round(rental.late_fee * GST) : 0);
  const left = rental.deposit - lateFee - (damageFee ?? 0);
  const close = useChange({
    run: (damage_fee: number) =>
      unwrap(
        api.POST("/api/v1/rentals/{reference}/close/", {
          params: { path: { reference: rental.reference } },
          body: { damage_fee },
        }),
      ),
    success: () => "Closed the rental.",
    onDone: onClose,
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (damageFee !== null) {
      close.mutate(damageFee);
    }
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <Field
        label="Damage, in rupees"
        hint="Leave it empty if everything is fine."
        error={damageFee === null ? "Enter an amount, such as 1500." : undefined}
      >
        {(control) => (
          <Input
            {...control}
            inputMode="decimal"
            value={damage}
            onChange={(event) => setDamage(event.target.value)}
          />
        )}
      </Field>
      <dl className="flex flex-col gap-1.5">
        <AmountRow name="Deposit">{rupees(rental.deposit)}</AmountRow>
        {lateFee > 0 && (
          <AmountRow name={isTaxed ? "Late fee, with GST" : "Late fee"}>
            −{rupees(lateFee)}
          </AmountRow>
        )}
        {Boolean(damageFee) && <AmountRow name="Damage">−{rupees(damageFee ?? 0)}</AmountRow>}
        <AmountRow name={left < 0 ? "The customer still owes" : "Goes back"} isTotal>
          {rupees(Math.abs(left))}
        </AmountRow>
      </dl>
      <FormError>{close.isError && messageOf(close.error)}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Not now</Button>
        <Button type="submit" look="main" busy={close.isPending} disabled={damageFee === null}>
          {left > 0 ? `Close and pay back ${rupees(left)}` : "Close"}
        </Button>
      </DialogButtons>
    </form>
  );
}
