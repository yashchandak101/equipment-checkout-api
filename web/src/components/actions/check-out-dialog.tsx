"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useHere, useNow } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, Input } from "@/components/ui/field";
import { cx } from "@/lib/cx";
import { dateTime, fromFieldValue, toFieldValue, usualDueTimes } from "@/lib/time";
import { ItemPicker, PersonPicker } from "./pickers";
import { useChange } from "./use-change";

type Props = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Already chosen when it's opened from an item. */
  item?: Pick<Schemas["Asset"], "id" | "asset_tag" | "name">;
};

export function CheckOutDialog(props: Props) {
  return (
    <Dialog open={props.open} onOpenChange={props.onOpenChange} title="Check out">
      {/* A new form each time it opens. */}
      <CheckOutForm {...props} />
    </Dialog>
  );
}

function CheckOutForm({ item: chosen, onOpenChange }: Props) {
  const { me, timeZone, can } = useHere();
  const now = useNow();
  const times = usualDueTimes(now, timeZone);
  const [item, setItem] = useState(chosen ?? null);
  const [person, setPerson] = useState<Parameters<typeof PersonPicker>[0]["value"]>(me);
  const [due, setDue] = useState(times[0]?.value ?? "");
  const [isIncomplete, setIsIncomplete] = useState(false);

  const checkOut = useChange({
    run: (body: Schemas["CheckOutInputRequest"], key) =>
      unwrap(
        api.POST("/api/v1/checkouts/", { body, params: { header: { "Idempotency-Key": key } } }),
      ),
    success: ({ asset_tag, due_at }) =>
      `Checked out ${asset_tag}. It's due back ${dateTime(due_at, timeZone, now)}.`,
    onDone: () => onOpenChange(false),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const dueAt = fromFieldValue(due, timeZone);
    if (!item || !person || !dueAt) {
      setIsIncomplete(true);
      return;
    }
    checkOut.mutate({
      asset_tag: item.asset_tag,
      due_at: dueAt.toISOString(),
      ...(person.employee_code === me.employee_code ? {} : { employee_code: person.employee_code }),
    });
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-5" noValidate>
      <Field label="Item" error={isIncomplete && !item ? "Choose an item." : undefined}>
        {(control) => <ItemPicker value={item} onChange={setItem} control={control} onlyHere />}
      </Field>
      {can("act_for_others") && (
        <Field label="For" error={isIncomplete && !person ? "Choose a person." : undefined}>
          {(control) => <PersonPicker value={person} onChange={setPerson} control={control} />}
        </Field>
      )}
      <div>
        <Field
          label="Due back"
          error={isIncomplete && !due ? "Choose when it comes back." : undefined}
        >
          {(control) => (
            <Input
              {...control}
              type="datetime-local"
              value={due}
              min={toFieldValue(now, timeZone)}
              onChange={(event) => setDue(event.target.value)}
            />
          )}
        </Field>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {times.map(({ label, value }) => (
            <button
              key={label}
              type="button"
              aria-pressed={value === due}
              onClick={() => setDue(value)}
              className={cx(
                "cursor-pointer rounded-md px-2.5 py-1.5 text-xs font-semibold",
                value === due ? "bg-ink text-white" : "bg-bench hover:bg-enamel",
              )}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <FormError>{checkOut.isError && messageOf(checkOut.error)}</FormError>
      <DialogButtons>
        <Button look="plain" onClick={() => onOpenChange(false)}>
          Cancel
        </Button>
        <Button type="submit" look="main" busy={checkOut.isPending}>
          Check out
        </Button>
      </DialogButtons>
    </form>
  );
}
