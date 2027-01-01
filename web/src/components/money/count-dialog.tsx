"use client";

import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, Input } from "@/components/ui/field";
import { type Counted, foundText, NOTES, sumOf } from "@/lib/cash";
import { rupees } from "@/lib/money";

type Props = { box: Schemas["CashBox"]; open: boolean; onClose: () => void };

export function CountDialog({ box, open, onClose }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title="Count the cash"
      description="How many of each are in the box? Kitroom adds them up."
    >
      <CountForm box={box} onClose={onClose} />
    </Dialog>
  );
}

function CountForm({ box, onClose }: Omit<Props, "open">) {
  const cache = useQueryClient();
  const [counted, setCounted] = useState<Counted>({ notes: {}, coins: "" });
  const [note, setNote] = useState("");
  const sum = sumOf(counted);
  const isFirst = box.last_count === null;
  const difference = (sum ?? 0) - box.expected;
  const isEmpty = !counted.coins.trim() && Object.values(counted.notes).every((text) => !text);
  const save = useChange({
    run: (body: Schemas["CountInputRequest"], key) =>
      unwrap(
        api.POST("/api/v1/money/cash/count/", {
          params: { header: { "Idempotency-Key": key } },
          body,
        }),
      ),
    success: ({ left, amount }) =>
      isFirst
        ? `You start with ${rupees(left)}.`
        : `Counted ${rupees(left)}, and ${foundText(amount)}.`,
    onDone: onClose,
    // Someone paid in the meantime. The page knows the new amount a moment later.
    onError: () => cache.invalidateQueries({ queryKey: queries.cashBox().queryKey }),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (sum !== null) {
      save.mutate({ counted: sum, expected: box.expected, note: note.trim() });
    }
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <div className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3">
        {NOTES.map((value) => (
          <Field key={value} label={`₹${value} notes`}>
            {(control) => (
              <Input
                {...control}
                inputMode="numeric"
                autoComplete="off"
                placeholder="0"
                value={counted.notes[value] ?? ""}
                onChange={(event) =>
                  setCounted({
                    ...counted,
                    notes: { ...counted.notes, [value]: event.target.value },
                  })
                }
              />
            )}
          </Field>
        ))}
        <div className="col-span-2 sm:col-span-3">
          <Field label="Coins, in rupees">
            {(control) => (
              <Input
                {...control}
                inputMode="decimal"
                autoComplete="off"
                placeholder="0"
                value={counted.coins}
                onChange={(event) => setCounted({ ...counted, coins: event.target.value })}
                className="max-w-36"
              />
            )}
          </Field>
        </div>
      </div>
      <output className="block rounded-md bg-bench p-4">
        <span className="figures block text-2xl font-semibold">
          {sum === null ? "Only numbers, please" : rupees(sum)}
        </span>
        <span className="block text-soft">
          {isFirst
            ? "That's what you start with."
            : isEmpty || sum === null
              ? `${rupees(box.expected)} should be in it.`
              : difference === 0
                ? "That's exactly right."
                : `${rupees(box.expected)} should be in it, so ${
                    difference < 0
                      ? `${rupees(-difference)} ${difference === -100 ? "is" : "are"} missing`
                      : `it's ${rupees(difference)} too much`
                  }.`}
        </span>
      </output>
      {!isFirst && !isEmpty && sum !== null && difference !== 0 && (
        <Field label="Do you know why?" hint="You can leave it empty.">
          {(control) => (
            <Input
              {...control}
              maxLength={200}
              autoComplete="off"
              value={note}
              onChange={(event) => setNote(event.target.value)}
            />
          )}
        </Field>
      )}
      <FormError>{save.isError && messageOf(save.error)}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Not now</Button>
        <Button type="submit" look="main" busy={save.isPending} disabled={sum === null || isEmpty}>
          Write it down
        </Button>
      </DialogButtons>
    </form>
  );
}
