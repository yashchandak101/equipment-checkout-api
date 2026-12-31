"use client";

import { useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { ReturnDialog } from "@/components/actions/return-dialog";
import { useChange } from "@/components/actions/use-change";
import { CloseRentalDialog } from "@/components/renting/close-dialog";
import { HandOverDialog } from "@/components/renting/hand-over-dialog";
import { StatusTag } from "@/components/renting/status";
import { useHere, useNow } from "@/components/shell/context";
import { AmountRow, AmountRows } from "@/components/shop/amounts";
import { Button, buttonClass } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { sayProblem } from "@/components/ui/messages";
import { ItemLink, PageHeader } from "@/components/ui/page";
import { daysText, periodText, today } from "@/lib/days";
import { rupees } from "@/lib/money";
import { STATES } from "@/lib/states";
import { dateTime } from "@/lib/time";

type Rental = Schemas["RentalDetail"];

export function RentalDetailScreen({ reference }: { reference: string }) {
  const { timeZone } = useHere();
  const now = useNow();
  const { data: rental } = useSuspenseQuery(queries.rental(reference));
  const isLate = rental.status === "OUT" && rental.last_day < today(timeZone, now);

  return (
    <>
      <p className="mb-3">
        <Link href="/rentals" className="text-soft underline-offset-3 hover:underline">
          Rentals
        </Link>
      </p>
      <PageHeader
        title={rental.customer_name}
        lead={
          <span className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <span className="tag-text text-ink">{rental.reference}</span>
            {periodText(rental.first_day, rental.last_day)}, {daysText(rental.days)}
            <StatusTag status={rental.status} isLate={isLate} />
          </span>
        }
        actions={<NextStep rental={rental} />}
      />
      <div className="grid gap-x-14 gap-y-10 lg:grid-cols-[1.4fr_1fr]">
        <div className="flex flex-col gap-10">
          <Items rental={rental} />
          <Part title="Payments">
            <ul>
              {rental.payments.map((payment) => (
                <li key={payment.id} className="border-t border-rule py-3 last:border-b">
                  <AmountRow
                    name={
                      <>
                        {PAYMENTS[payment.status]}{" "}
                        <span className="figures">
                          {dateTime(payment.paid_at ?? payment.created_at, timeZone, now)}
                        </span>
                      </>
                    }
                  >
                    {rupees(payment.amount)}
                  </AmountRow>
                  {payment.refunds.map((refund) => (
                    <AmountRow key={refund.id} name={REFUNDS[refund.status]}>
                      −{rupees(refund.amount)}
                    </AmountRow>
                  ))}
                </li>
              ))}
            </ul>
            {rental.payments.length === 0 && <p className="text-soft">Nothing was paid yet.</p>}
          </Part>
        </div>
        <div className="flex flex-col gap-10">
          <Part title="Customer">
            <address className="flex flex-col gap-1 not-italic">
              <a href={`tel:${rental.customer.phone}`} className="underline underline-offset-3">
                {rental.customer.phone}
              </a>
              <a href={`mailto:${rental.customer.email}`} className="underline underline-offset-3">
                {rental.customer.email}
              </a>
              <span className="whitespace-pre-line">{rental.customer.address}</span>
              <span>{STATES[rental.customer.state]}</span>
              {rental.customer.gstin && <span>GSTIN {rental.customer.gstin}</span>}
            </address>
            <Link
              href={`/rental/${rental.link_token}`}
              className="mt-3 inline-block font-semibold underline underline-offset-3"
            >
              See what the customer sees
            </Link>
          </Part>
          <Part title="Amounts">
            <AmountRows {...rental} />
            <Fees rental={rental} />
            <p className="mt-4 flex flex-wrap gap-x-4">
              {rental.invoices.map((invoice) => (
                <Link
                  key={invoice.id}
                  href={`/rental/${rental.link_token}/invoice/${invoice.id}`}
                  className="font-semibold underline underline-offset-3"
                >
                  Invoice {invoice.number}
                </Link>
              ))}
            </p>
          </Part>
        </div>
      </div>
    </>
  );
}

const PAYMENTS: Record<Schemas["PaymentStatus"], string> = {
  PENDING: "Started, but not paid",
  PAID: "Paid",
  FAILED: "Failed",
};
const REFUNDS: Record<Schemas["RefundStatus"], string> = {
  PENDING: "On its way back",
  DONE: "Paid back",
  FAILED: "Couldn't be paid back. Do it by hand, at the payment provider",
};

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="title mb-3 text-xl">{title}</h2>
      {children}
    </section>
  );
}

/** What's booked, until it's picked up. Then what's out, and what came back. */
function Items({ rental }: { rental: Rental }) {
  const { timeZone } = useHere();
  const now = useNow();
  const [returning, setReturning] = useState<Schemas["CheckOut"] | null>(null);
  const isOut = rental.checkouts.length > 0;
  return (
    <Part title="Items">
      <ul className="border-b border-rule">
        {rental.lines.map((line) => (
          <li key={line.product} className="flex justify-between gap-4 border-t border-rule py-3">
            <span>
              {line.quantity > 1 && `${line.quantity} × `}
              {line.name}
              {!isOut && (
                <span className="tag-text block text-soft">
                  {rental.booked_items
                    .filter(({ product }) => product === line.product)
                    .map(({ asset_tag }) => asset_tag)
                    .join(", ")}
                </span>
              )}
            </span>
            <span className="figures">{rupees(line.rent)}</span>
          </li>
        ))}
      </ul>
      {isOut && (
        <ul className="mt-6 border-b border-rule">
          {rental.checkouts.map((row) => (
            <li
              key={row.id}
              className="flex min-h-14 items-center justify-between gap-4 border-t border-rule py-2"
            >
              <span>
                <ItemLink item={row} /> {row.asset_name}
                {row.condition_note && (
                  <span className="block text-soft">{row.condition_note}</span>
                )}
              </span>
              {row.returned_at ? (
                <span className="figures text-soft">
                  Back {dateTime(row.returned_at, timeZone, now)}
                </span>
              ) : (
                <Button onClick={() => setReturning(row)}>Return</Button>
              )}
            </li>
          ))}
        </ul>
      )}
      <ReturnDialog checkOut={returning} onClose={() => setReturning(null)} />
    </Part>
  );
}

function Fees({ rental }: { rental: Rental }) {
  const rows = [
    { name: "Late fee", amount: rental.late_fee },
    { name: "Damage", amount: rental.damage_fee },
    { name: "GST on the late fee", amount: rental.fee_gst },
    { name: "Still to be paid", amount: rental.owed },
  ].filter(({ amount }) => amount > 0);
  return rows.length > 0 ? (
    <dl className="mt-4 flex flex-col gap-1.5 border-t border-rule pt-4">
      {rows.map(({ name, amount }) => (
        <AmountRow key={name} name={name}>
          {rupees(amount)}
        </AmountRow>
      ))}
    </dl>
  ) : null;
}

function NextStep({ rental }: { rental: Rental }) {
  const [open, setOpen] = useState<"hand-over" | "close" | "cancel" | null>(null);
  const close = () => setOpen(null);
  return (
    <>
      {(rental.status === "HELD" || rental.status === "CONFIRMED") && (
        <Button onClick={() => setOpen("cancel")}>Cancel</Button>
      )}
      {rental.status === "CONFIRMED" && (
        <Button look="main" onClick={() => setOpen("hand-over")}>
          Hand over
        </Button>
      )}
      {rental.status === "BACK" && (
        <Button look="main" onClick={() => setOpen("close")}>
          Check and close
        </Button>
      )}
      {rental.status === "OUT" && (
        <a href={`tel:${rental.customer.phone}`} className={buttonClass()}>
          Call {rental.customer_name.split(" ")[0]}
        </a>
      )}
      <HandOverDialog rental={rental} open={open === "hand-over"} onClose={close} />
      <CloseRentalDialog rental={rental} open={open === "close"} onClose={close} />
      <CancelDialog rental={rental} open={open === "cancel"} onClose={close} />
    </>
  );
}

type DialogProps = { rental: Rental; open: boolean; onClose: () => void };

function CancelDialog({ rental, open, onClose }: DialogProps) {
  const cancel = useChange({
    run: (reference: string) =>
      unwrap(api.POST("/api/v1/rentals/{reference}/cancel/", { params: { path: { reference } } })),
    success: () => "Cancelled the rental.",
    onDone: onClose,
    onError: sayProblem,
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title="Cancel this rental?"
      description={
        rental.status === "CONFIRMED"
          ? `${rental.customer_name} gets all ${rupees(rental.total)} back, because you're the one who cancels.`
          : "Nothing was paid yet."
      }
    >
      <DialogButtons>
        <Button onClick={onClose}>Keep it</Button>
        <Button
          look="danger"
          busy={cancel.isPending}
          onClick={() => cancel.mutate(rental.reference)}
        >
          Cancel the rental
        </Button>
      </DialogButtons>
    </Dialog>
  );
}
