"use client";

import { useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { ReturnDialog } from "@/components/actions/return-dialog";
import { useChange } from "@/components/actions/use-change";
import { ExtendDialog } from "@/components/counter/extend-dialog";
import { idText } from "@/components/counter/id-form";
import { PayBackChoice, RefundDialog, usualWay } from "@/components/counter/pay-back";
import { PaymentDialog } from "@/components/counter/payment-dialog";
import { WAYS } from "@/components/counter/payment-fields";
import { CloseRentalDialog } from "@/components/renting/close-dialog";
import { ContactList, PhoneNumber, WhatsAppMenu } from "@/components/renting/contact";
import { HandOverDialog } from "@/components/renting/hand-over-dialog";
import { StatusTag } from "@/components/renting/status";
import { useHere, useNow } from "@/components/shell/context";
import { AmountRow, AmountRows, signed } from "@/components/shop/amounts";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { sayProblem } from "@/components/ui/messages";
import { ItemLink, PageHeader } from "@/components/ui/page";
import { daysText, periodText, today } from "@/lib/days";
import { countOf, toPack } from "@/lib/kits";
import { listText } from "@/lib/lists";
import { rupees } from "@/lib/money";
import { STATES } from "@/lib/states";
import { dateTime } from "@/lib/time";

type Rental = Schemas["RentalDetail"];
type Refund = Rental["payments"][number]["refunds"][number];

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
            <StatusTag status={rental.status} isLate={isLate} isRequest={rental.is_request} />
          </span>
        }
        actions={<NextStep rental={rental} />}
      />
      <div className="grid gap-x-14 gap-y-10 lg:grid-cols-[1.4fr_1fr]">
        <div className="flex flex-col gap-10">
          <Items rental={rental} />
          <Payments rental={rental} />
          <Part title="Contact">
            <ContactList rental={rental} />
          </Part>
        </div>
        <div className="flex flex-col gap-10">
          <Part title="Customer">
            <address className="flex flex-col gap-1 not-italic">
              <Link
                href={`/customers/${rental.customer.id}`}
                className="font-semibold underline underline-offset-3"
              >
                {rental.customer.full_name}
              </Link>
              <PhoneNumber number={rental.customer.phone} />
              {rental.customer.email && (
                <a
                  href={`mailto:${rental.customer.email}`}
                  className="underline underline-offset-3"
                >
                  {rental.customer.email}
                </a>
              )}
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
          <Papers rental={rental} />
          <Part title="Amounts">
            <AmountRows {...rental} />
            <Bill rental={rental} />
            {rental.made_by && (
              <p className="mt-3 text-soft">{rental.made_by} made this at the counter.</p>
            )}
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
  BY_HAND: "You still have to give this back",
  DONE: "Paid back",
  FAILED: "The bank refused it. Give it back by hand",
};
const wayName = (provider: string) =>
  WAYS.find(({ value }) => value === provider)?.name ?? "Online";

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
        {toPack(rental.lines, rental.booked_items).map(({ line, packed }) => (
          <li key={line.product} className="flex justify-between gap-4 border-t border-rule py-3">
            <span>
              {countOf(line)}
              {line.contents.length > 0 ? (
                <ul aria-label={`In ${line.name}`} className="mt-1 text-soft">
                  {packed.map((one) => (
                    <li key={one.product}>
                      {countOf(one)}{" "}
                      {!isOut && <span className="tag-text">{one.tags.join(", ")}</span>}
                    </li>
                  ))}
                </ul>
              ) : (
                !isOut && (
                  <span className="tag-text block text-soft">{packed[0]?.tags.join(", ")}</span>
                )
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
                {row.parts.length > 0 && !row.returned_at && (
                  <span className="block text-soft">With {listText(row.parts)}</span>
                )}
                {row.missing.length > 0 && (
                  <span className="block font-semibold text-late-ink">
                    Missing: {listText(row.missing)}
                  </span>
                )}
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

/** Who they really are, and what they signed. Nothing for a shop that wants neither. */
function Papers({ rental }: { rental: Rental }) {
  const { timeZone } = useHere();
  const now = useNow();
  const { agreements, needs_id, needs_signature, customer, link_token } = rental;
  const seen = customer.id_check;
  if (!needs_id && !seen && !needs_signature && agreements.length === 0) {
    return null;
  }
  return (
    <Part title="Papers">
      <ul className="flex flex-col gap-2">
        {(needs_id || seen) && (
          <li>
            {seen ? `${idText(seen)}, seen by ${seen.seen_by}` : "Nobody has seen their ID yet."}
          </li>
        )}
        {needs_signature && (
          <li>
            They haven't signed yet. They can do it at the counter, or on{" "}
            <Link
              href={`/rental/${link_token}/agreement`}
              className="font-semibold underline underline-offset-3"
            >
              their own page
            </Link>
            .
          </li>
        )}
        {agreements.map((agreement) => (
          <li key={agreement.id}>
            <Link
              href={`/rental/${link_token}/agreement/${agreement.id}`}
              className="font-semibold underline underline-offset-3"
            >
              Agreement
            </Link>
            , signed by {agreement.signed_by} {dateTime(agreement.signed_at, timeZone, now)}
            {agreement.witness ? ` with ${agreement.witness}` : " on their own page"}
          </li>
        ))}
      </ul>
    </Part>
  );
}

function Payments({ rental }: { rental: Rental }) {
  const { timeZone } = useHere();
  const now = useNow();
  const [givingBack, setGivingBack] = useState<Refund | null>(null);
  const undo = useChange({
    run: (payment: string) =>
      unwrap(
        api.POST("/api/v1/rentals/{reference}/payments/{payment}/undo/", {
          params: { path: { reference: rental.reference, payment } },
        }),
      ),
    success: () => "Undid that payment. The books show both.",
    onError: sayProblem,
  });
  return (
    <Part title="Payments">
      <ul>
        {rental.payments.map((payment) => (
          <li key={payment.id} className="border-t border-rule py-3 last:border-b">
            <dl>
              <AmountRow
                name={
                  <>
                    {payment.is_by_hand ? wayName(payment.provider) : PAYMENTS[payment.status]}{" "}
                    <span className="figures">
                      {dateTime(payment.paid_at ?? payment.created_at, timeZone, now)}
                    </span>
                    {payment.taken_by && `, taken by ${payment.taken_by}`}
                    {payment.note && <span className="tag-text block">{payment.note}</span>}
                  </>
                }
              >
                {rupees(payment.amount)}
              </AmountRow>
              {payment.refunds.map((refund) => (
                <AmountRow
                  key={refund.id}
                  name={
                    <>
                      {refund.reason === "MISTAKE" ? "That was a mistake" : REFUNDS[refund.status]}
                      {(refund.status === "BY_HAND" || refund.status === "FAILED") && (
                        <Button size="small" onClick={() => setGivingBack(refund)} className="ml-3">
                          Give it back
                        </Button>
                      )}
                    </>
                  }
                >
                  −{rupees(refund.amount)}
                </AmountRow>
              ))}
            </dl>
            {payment.is_by_hand && payment.refunds.length === 0 && canUndo(rental) && (
              <Button
                look="quiet"
                size="small"
                busy={undo.isPending && undo.variables === payment.id}
                onClick={() => undo.mutate(payment.id)}
                className="-ml-3"
              >
                That was a mistake
              </Button>
            )}
          </li>
        ))}
      </ul>
      {rental.payments.length === 0 && <p className="text-soft">Nothing was paid yet.</p>}
      <RefundDialog rental={rental} refund={givingBack} onClose={() => setGivingBack(null)} />
    </Part>
  );
}

const canUndo = ({ status }: Rental) => status !== "CANCELLED" && status !== "CLOSED";

function Bill({ rental }: { rental: Rental }) {
  const rows = [
    { name: "Late fee", amount: rental.late_fee },
    { name: "Damage", amount: rental.damage_fee },
    { name: "GST on the late fee", amount: rental.fee_gst },
    { name: "Rounding of the fee", amount: rental.fee_rounding },
    { name: "Paid", amount: rental.owed > 0 ? rental.paid : 0 },
    { name: "Still open", amount: Math.max(0, rental.owed) },
  ].filter(({ amount }) => amount !== 0);
  return rows.length > 0 ? (
    <dl className="mt-4 flex flex-col gap-1.5 border-t border-rule pt-4">
      {rows.map(({ name, amount }) => (
        <AmountRow key={name} name={name} isTotal={name === "Still open"}>
          {signed(amount)}
        </AmountRow>
      ))}
    </dl>
  ) : null;
}

type Step = "hand-over" | "close" | "cancel" | "pay" | "extend";

function NextStep({ rental }: { rental: Rental }) {
  const [open, setOpen] = useState<Step | null>(null);
  const close = () => setOpen(null);
  const { status, is_request, owed } = rental;
  const accept = useChange({
    run: (reference: string) =>
      unwrap(api.POST("/api/v1/rentals/{reference}/accept/", { params: { path: { reference } } })),
    success: ({ customer_name }) => `${customer_name} can have it. They know that now.`,
    onError: sayProblem,
  });
  const isWaiting = status === "HELD" && is_request;
  return (
    <>
      {(status === "HELD" || status === "CONFIRMED") && (
        <Button onClick={() => setOpen("cancel")}>{isWaiting ? "Say no" : "Cancel"}</Button>
      )}
      {status !== "HELD" && status !== "EXPIRED" && <WhatsAppMenu rental={rental} />}
      {(status === "CONFIRMED" || status === "OUT") && (
        <Button onClick={() => setOpen("extend")}>Keep it longer</Button>
      )}
      {owed > 0 && !isWaiting && (
        <Button look={status === "CLOSED" ? "main" : "plain"} onClick={() => setOpen("pay")}>
          Take a payment
        </Button>
      )}
      {isWaiting && (
        <Button look="main" busy={accept.isPending} onClick={() => accept.mutate(rental.reference)}>
          Say yes
        </Button>
      )}
      {status === "CONFIRMED" && (
        <Button look="main" onClick={() => setOpen("hand-over")}>
          Hand over
        </Button>
      )}
      {status === "BACK" && (
        <Button look="main" onClick={() => setOpen("close")}>
          Check and close
        </Button>
      )}
      <PaymentDialog rental={rental} open={open === "pay"} onClose={close} />
      <ExtendDialog rental={rental} open={open === "extend"} onClose={close} />
      <HandOverDialog rental={rental} open={open === "hand-over"} onClose={close} />
      <CloseRentalDialog rental={rental} open={open === "close"} onClose={close} />
      <CancelDialog rental={rental} open={open === "cancel"} onClose={close} />
    </>
  );
}

type DialogProps = { rental: Rental; open: boolean; onClose: () => void };

function CancelDialog({ rental, open, onClose }: DialogProps) {
  const [paysBack, setPaysBack] = useState(usualWay(rental));
  const cancel = useChange({
    run: (reference: string) =>
      unwrap(
        api.POST("/api/v1/rentals/{reference}/cancel/", {
          params: { path: { reference } },
          body: { pay_back_by: paysBack || null },
        }),
      ),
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
        rental.paid > 0
          ? `${rental.customer_name} gets all ${rupees(rental.paid)} back, because you're the one who cancels.`
          : "Nothing was paid yet."
      }
    >
      {rental.paid > 0 && (
        <PayBackChoice
          rental={rental}
          amount={rental.paid}
          value={paysBack}
          onChange={setPaysBack}
        />
      )}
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
