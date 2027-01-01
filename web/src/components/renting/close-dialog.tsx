"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { PayBackChoice, usualWay } from "@/components/counter/pay-back";
import { AmountRow } from "@/components/shop/amounts";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, Input } from "@/components/ui/field";
import { listText } from "@/lib/lists";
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
      description="What's open comes out of the deposit. The rest goes back to the customer."
    >
      <CloseForm rental={rental} onClose={onClose} />
    </Dialog>
  );
}

function CloseForm({ rental, onClose }: Omit<Props, "open">) {
  const [damage, setDamage] = useState("");
  const missing = rental.checkouts.flatMap((row) =>
    row.missing.map((part) => `${part} of ${row.asset_tag}`),
  );
  const damageFee = damage.trim() ? toPaise(damage) : 0;
  const isTaxed = rental.cgst + rental.igst > 0;
  const lateFee = rental.late_fee + (isTaxed ? Math.round(rental.late_fee * GST) : 0);
  const left = rental.deposit - rental.owed - lateFee - (damageFee ?? 0);
  const [paysBack, setPaysBack] = useState(usualWay(rental));
  const close = useChange({
    run: (damage_fee: number) =>
      unwrap(
        api.POST("/api/v1/rentals/{reference}/close/", {
          params: { path: { reference: rental.reference } },
          body: { damage_fee, pay_back_by: paysBack || null },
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
      {missing.length > 0 && (
        <p className="rounded-md bg-late-wash px-3.5 py-2.5 font-semibold text-late-ink">
          Missing: {listText(missing)}
        </p>
      )}
      <Field
        label="Damage and missing things, in rupees"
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
        {rental.owed > 0 && <AmountRow name="Not paid yet">−{rupees(rental.owed)}</AmountRow>}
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
      {left > 0 && (
        <PayBackChoice rental={rental} amount={left} value={paysBack} onChange={setPaysBack} />
      )}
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
