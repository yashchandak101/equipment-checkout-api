"use client";

import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, Input } from "@/components/ui/field";
import { addDays, countDays, daysText, dayText, isDay } from "@/lib/days";
import { rupees } from "@/lib/money";

type Rental = Schemas["RentalDetail"];
type Props = { rental: Rental; open: boolean; onClose: () => void };

export function ExtendDialog({ rental, open, onClose }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title="Keep it longer"
      description={`Until now, everything has to be back on ${dayText(rental.last_day)}.`}
    >
      <ExtendForm rental={rental} onClose={onClose} />
    </Dialog>
  );
}

function ExtendForm({ rental, onClose }: Omit<Props, "open">) {
  const earliest = addDays(rental.last_day, 1);
  const [until, setUntil] = useState(earliest);
  const isLonger = isDay(until) && until >= earliest;
  const price = useQuery({
    ...queries.extension(rental.reference, until),
    enabled: isLonger,
  });
  const extend = useChange({
    run: (last_day: string) =>
      unwrap(
        api.POST("/api/v1/rentals/{reference}/extend/", {
          params: { path: { reference: rental.reference } },
          body: { last_day },
        }),
      ),
    success: ({ last_day, customer_name }) => `${customer_name} has it until ${dayText(last_day)}.`,
    onDone: onClose,
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (isLonger) {
      extend.mutate(until);
    }
  };
  const problem = extend.error ?? (isLonger ? price.error : null);
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <Field label="New last day">
        {(control) => (
          <Input
            {...control}
            type="date"
            required
            min={earliest}
            value={until}
            onChange={(event) => setUntil(event.target.value)}
            className="sm:max-w-52"
          />
        )}
      </Field>
      {isLonger && price.data && (
        <p className="text-base">
          {daysText(countDays(earliest, until))} more cost{" "}
          <strong className="figures">{rupees(price.data.total)}</strong>
          {price.data.total > price.data.rent && ", with GST"}. They can pay that now or when they
          come back.
        </p>
      )}
      <FormError>{problem && messageOf(problem)}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Not now</Button>
        <Button type="submit" look="main" busy={extend.isPending} disabled={!isLonger}>
          They can keep it
        </Button>
      </DialogButtons>
    </form>
  );
}
