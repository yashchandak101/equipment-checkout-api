"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Choices } from "@/components/ui/choices";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, Input } from "@/components/ui/field";
import { rupees, toPaise } from "@/lib/money";

type Kind = Schemas["CashMoveKind"];
type Way = "to-bank" | "spent" | "to-owner" | "from-bank" | "from-owner";

const WAYS: Record<Way, { name: string; kind: Kind; isOut: boolean }> = {
  "to-bank": { name: "To the bank", kind: "BANK", isOut: true },
  spent: { name: "Spent on something", kind: "SPENT", isOut: true },
  "to-owner": { name: "To the owner", kind: "OWNER", isOut: true },
  "from-bank": { name: "In, from the bank", kind: "BANK", isOut: false },
  "from-owner": { name: "In, from the owner", kind: "OWNER", isOut: false },
};
const CHOICES = (Object.keys(WAYS) as Way[]).map((value) => ({ value, name: WAYS[value].name }));

type Props = { box: Schemas["CashBox"]; open: boolean; onClose: () => void };

export function MoveDialog({ box, open, onClose }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title="Take cash out, or put some in"
      description="For everything without a customer. So nobody misses it when they count."
    >
      <MoveForm box={box} onClose={onClose} />
    </Dialog>
  );
}

function MoveForm({ box, onClose }: Omit<Props, "open">) {
  const [way, setWay] = useState<Way>("to-bank");
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const { kind, isOut } = WAYS[way];
  const typed = toPaise(text);
  const amount = typed && !(isOut && typed > box.expected) ? typed : null;
  const save = useChange({
    run: (body: Schemas["CashMoveInputRequest"], key) =>
      unwrap(
        api.POST("/api/v1/money/cash/move/", {
          params: { header: { "Idempotency-Key": key } },
          body,
        }),
      ),
    success: ({ left }) => `Wrote it down. ${rupees(left)} should be in the box now.`,
    onDone: onClose,
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (amount !== null) {
      save.mutate({ kind, amount: isOut ? -amount : amount, note: note.trim() });
    }
  };
  const problems = save.error instanceof ApiError ? save.error.fields : {};
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <Choices label="Where it goes" value={way} onChange={setWay} choices={CHOICES} />
      <Field
        label="Amount, in rupees"
        error={
          text.trim() && amount === null
            ? isOut
              ? `There's only ${rupees(box.expected)} in the box.`
              : "Enter an amount, such as 500."
            : problems.amount
        }
      >
        {(control) => (
          <Input
            {...control}
            required
            inputMode="decimal"
            autoComplete="off"
            value={text}
            onChange={(event) => setText(event.target.value)}
            className="sm:max-w-44"
          />
        )}
      </Field>
      <Field
        label={kind === "SPENT" ? "What was it for?" : "Note"}
        hint={kind === "SPENT" ? undefined : "You can leave it empty."}
        error={problems.note}
      >
        {(control) => (
          <Input
            {...control}
            required={kind === "SPENT"}
            maxLength={200}
            autoComplete="off"
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
        )}
      </Field>
      <FormError>
        {save.isError && Object.keys(problems).length === 0 && messageOf(save.error)}
      </FormError>
      <DialogButtons>
        <Button onClick={onClose}>Not now</Button>
        <Button type="submit" look="main" busy={save.isPending} disabled={amount === null}>
          {isOut ? "Take" : "Put"} {amount === null ? "it" : rupees(amount)} {isOut ? "out" : "in"}
        </Button>
      </DialogButtons>
    </form>
  );
}
