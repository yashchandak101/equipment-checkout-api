"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { queries, type Schemas } from "@/api/queries";
import { WAYS } from "@/components/counter/payment-fields";
import { useHere, useNow } from "@/components/shell/context";
import { AmountRow, signed } from "@/components/shop/amounts";
import { Button } from "@/components/ui/button";
import { foundText } from "@/lib/cash";
import { rupees } from "@/lib/money";
import { dateTime } from "@/lib/time";
import { CountDialog } from "./count-dialog";
import { MoveDialog } from "./move-dialog";

type Box = Schemas["CashBox"];

/** What should be in the cash box, and what happened since someone looked into it. */
export function CashBox() {
  const { data: box } = useQuery(queries.cashBox());
  const [open, setOpen] = useState<"count" | "move" | null>(null);
  if (!box) {
    return null;
  }
  return (
    <section
      aria-labelledby="cash-box"
      className="mb-12 rounded-lg bg-paper p-5 ring-1 ring-rule sm:p-6"
    >
      <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-5">
        <div>
          <h2 id="cash-box" className="title text-xl">
            Cash box
          </h2>
          <p className="mt-2 text-base">
            <strong className="figures text-2xl">{rupees(box.expected)}</strong> should be in it.
          </p>
          <LastCount box={box} />
        </div>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => setOpen("move")}>Take out or put in</Button>
          <Button look="main" onClick={() => setOpen("count")}>
            Count it
          </Button>
        </div>
      </div>
      <Changes box={box} />
      <CountDialog box={box} open={open === "count"} onClose={() => setOpen(null)} />
      <MoveDialog box={box} open={open === "move"} onClose={() => setOpen(null)} />
    </section>
  );
}

function LastCount({ box: { last_count: last } }: { box: Box }) {
  const { timeZone } = useHere();
  const now = useNow();
  return (
    <p className="mt-1 max-w-prose text-soft">
      {last
        ? `${last.by} counted it on ${dateTime(last.at, timeZone, now)}, and ${foundText(last.amount)}.`
        : "Nobody has counted it yet. Do it once, and the books know what you start with."}
    </p>
  );
}

const wayName = (provider: string) =>
  WAYS.find(({ value }) => value === provider)?.name ?? "Online";

function Changes({ box: { last_count, since_then, today } }: { box: Box }) {
  const changes = [
    { name: "Paid by customers", amount: since_then.from_customers },
    { name: "Given back to customers", amount: since_then.back_to_customers },
    { name: "Taken out or put in", amount: since_then.taken_or_put_in },
  ].filter(({ amount }) => amount !== 0);
  if (changes.length + today.length === 0) {
    return null;
  }
  return (
    <div className="mt-5 grid gap-x-14 gap-y-5 border-t border-rule pt-4 sm:grid-cols-2">
      {changes.length > 0 && (
        <div>
          <h3 className="mb-1.5 font-semibold">
            {last_count ? "In the box since then" : "In the box until now"}
          </h3>
          <dl className="flex flex-col gap-1">
            {changes.map(({ name, amount }) => (
              <AmountRow key={name} name={name}>
                {signed(amount)}
              </AmountRow>
            ))}
          </dl>
        </div>
      )}
      {today.length > 0 && (
        <div>
          <h3 className="mb-1.5 font-semibold">What customers paid today</h3>
          <dl className="flex flex-col gap-1">
            {today.map(({ provider, amount, count }) => (
              <AmountRow
                key={provider}
                name={`${wayName(provider)}, ${count === 1 ? "once" : `${count} times`}`}
              >
                {rupees(amount)}
              </AmountRow>
            ))}
          </dl>
        </div>
      )}
    </div>
  );
}
