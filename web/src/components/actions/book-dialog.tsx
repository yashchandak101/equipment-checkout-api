"use client";

import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useHere, useNow } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, Input } from "@/components/ui/field";
import { dateTime, fromFieldValue, toFieldValue } from "@/lib/time";
import { ItemPicker, PersonPicker } from "./pickers";
import { useChange } from "./use-change";

type Props = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  item?: Pick<Schemas["Asset"], "id" | "asset_tag" | "name">;
};

export function BookDialog(props: Props) {
  return (
    <Dialog
      open={props.open}
      onOpenChange={props.onOpenChange}
      title="Book an item"
      description="It's kept for that time. Anyone who wants it then has to choose something else."
    >
      <BookForm {...props} />
    </Dialog>
  );
}

function BookForm({ item: chosen, onOpenChange }: Props) {
  const { me, timeZone, can } = useHere();
  const now = useNow();
  const tomorrow = toFieldValue(now + 24 * 60 * 60 * 1000, timeZone).slice(0, 10);
  const [item, setItem] = useState(chosen ?? null);
  const [person, setPerson] = useState<Parameters<typeof PersonPicker>[0]["value"]>(me);
  const [from, setFrom] = useState(`${tomorrow}T09:00`);
  const [until, setUntil] = useState(`${tomorrow}T18:00`);
  const [isIncomplete, setIsIncomplete] = useState(false);

  const book = useChange({
    run: (body: Schemas["ReservationInputRequest"], key) =>
      unwrap(
        api.POST("/api/v1/reservations/", {
          body,
          params: { header: { "Idempotency-Key": key } },
        }),
      ),
    success: ({ asset_tag, starts_at }) =>
      `Booked ${asset_tag} from ${dateTime(starts_at, timeZone, now)}.`,
    onDone: () => onOpenChange(false),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const startsAt = fromFieldValue(from, timeZone);
    const endsAt = fromFieldValue(until, timeZone);
    if (!item || !person || !startsAt || !endsAt) {
      setIsIncomplete(true);
      return;
    }
    book.mutate({
      asset_tag: item.asset_tag,
      starts_at: startsAt.toISOString(),
      ends_at: endsAt.toISOString(),
      ...(person.employee_code === me.employee_code ? {} : { employee_code: person.employee_code }),
    });
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-5" noValidate>
      <Field label="Item" error={isIncomplete && !item ? "Choose an item." : undefined}>
        {(control) => <ItemPicker value={item} onChange={setItem} control={control} />}
      </Field>
      {item && <TakenTimes id={item.id} />}
      {can("act_for_others") && (
        <Field label="For" error={isIncomplete && !person ? "Choose a person." : undefined}>
          {(control) => <PersonPicker value={person} onChange={setPerson} control={control} />}
        </Field>
      )}
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="From">
          {(control) => (
            <Input
              {...control}
              type="datetime-local"
              value={from}
              min={toFieldValue(now, timeZone)}
              onChange={(event) => setFrom(event.target.value)}
            />
          )}
        </Field>
        <Field label="Until">
          {(control) => (
            <Input
              {...control}
              type="datetime-local"
              value={until}
              min={from}
              onChange={(event) => setUntil(event.target.value)}
            />
          )}
        </Field>
      </div>
      <FormError>{book.isError && messageOf(book.error)}</FormError>
      <DialogButtons>
        <Button onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button type="submit" look="main" busy={book.isPending}>
          Book
        </Button>
      </DialogButtons>
    </form>
  );
}

/** Shown before someone picks a time, so they don't have to guess and be refused. */
function TakenTimes({ id }: { id: number }) {
  const { timeZone } = useHere();
  const now = useNow();
  const { data: periods } = useQuery(queries.schedule(id));
  if (!periods?.length) {
    return null;
  }
  return (
    <div className="-mt-2 rounded-md bg-bench px-3.5 py-2.5 text-xs">
      <p className="font-semibold">Already taken</p>
      <ul className="figures mt-0.5 text-soft">
        {periods.slice(0, 5).map(({ kind, starts_at, ends_at }) => (
          <li key={starts_at}>
            {kind === "checked_out" ? "Out now" : dateTime(starts_at, timeZone, now)} until{" "}
            {dateTime(ends_at, timeZone, now)}
          </li>
        ))}
        {periods.length > 5 && <li>and {periods.length - 5} more times</li>}
      </ul>
    </div>
  );
}
