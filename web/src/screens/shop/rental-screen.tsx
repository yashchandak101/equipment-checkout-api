"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { ShapeIcon } from "@/components/board/shapes";
import { AmountRow, AmountRows, signed } from "@/components/shop/amounts";
import { type Proof, usePayment } from "@/components/shop/payment";
import { Button, buttonClass } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { FormError } from "@/components/ui/field";
import { QrCode } from "@/components/ui/qr-code";
import { cx } from "@/lib/cx";
import { hourText, periodText } from "@/lib/days";
import { countOf, insideText } from "@/lib/kits";
import { listText } from "@/lib/lists";
import { rupees } from "@/lib/money";
import { dateTime, duration } from "@/lib/time";

type Rental = Schemas["CustomerRental"];
type Props = { token: string; initial: Rental; startedAt: number };

export function RentalScreen({ token, initial, startedAt }: Props) {
  const cache = useQueryClient();
  const path = { token };
  const queryKey = ["rental-link", token];
  const { data: rental } = useQuery({
    queryKey,
    queryFn: () => unwrap(api.GET("/api/v1/rental-links/{token}/", { params: { path } })),
    initialData: initial,
    // While someone pays, the bank's message can arrive any second.
    refetchInterval: ({ state }) => (state.data?.status === "HELD" ? 4000 : 60_000),
  });
  const show = (next: Rental) => cache.setQueryData(queryKey, next);
  const now = useClock(startedAt);
  const { status, shop, to_pay } = rental;
  const zone = shop.timezone;

  return (
    <>
      <header className="pegboard">
        <div className="mx-auto max-w-5xl px-4 py-10 sm:px-8 sm:py-14">
          <p className="mb-2 text-base">
            <Link href={`/shop/${shop.slug}`} className="underline underline-offset-3">
              {shop.name}
            </Link>
          </p>
          <h1 className="title text-3xl sm:text-5xl">{HEADLINES[status](rental)}</h1>
          <p className="mt-3 max-w-2xl text-base" aria-live="polite">
            {explanationOf(rental, now)}
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            {to_pay > 0 && shop.pays_online && (
              <PayButton token={token} rental={rental} onPaid={show} />
            )}
            {rental.can_sign && (
              <Link
                href={`/rental/${token}/agreement`}
                className={buttonClass(to_pay > 0 && shop.pays_online ? "onWall" : "main")}
              >
                Sign the agreement
              </Link>
            )}
            {(status === "HELD" || status === "CONFIRMED") && (
              <CancelButton token={token} rental={rental} onCancelled={show} />
            )}
          </div>
        </div>
      </header>
      <main className="mx-auto grid max-w-5xl gap-x-14 gap-y-10 px-4 py-10 sm:px-8 md:grid-cols-[1.2fr_1fr]">
        <section>
          <h2 className="title mb-3 text-xl">{periodText(rental.first_day, rental.last_day)}</h2>
          <ul className="border-b border-rule">
            {rental.lines.map((line) => (
              <li key={line.product} className="flex items-center gap-4 border-t border-rule py-3">
                <span className="grid size-12 shrink-0 place-items-center rounded-sm bg-wall">
                  <ShapeIcon shape={line.shape} className="size-9 text-enamel" />
                </span>
                <span className="grow">
                  <span className="font-semibold">{countOf(line)}</span>
                  {line.contents.length + line.parts.length > 0 && (
                    <span className="block text-soft">
                      With {insideText(line.contents) || listText(line.parts)}
                    </span>
                  )}
                </span>
                <span className="figures">{rupees(line.rent)}</span>
              </li>
            ))}
          </ul>
          <dl className="mt-6 grid grid-cols-[auto_1fr] gap-x-6 gap-y-2">
            <dt className="text-soft">Rental</dt>
            <dd className="tag-text text-base">{rental.reference}</dd>
            <dt className="text-soft">Pick up</dt>
            <dd>{dateTime(rental.starts_at, zone, now)}, or later</dd>
            <dt className="text-soft">Bring back</dt>
            <dd>{dateTime(rental.ends_at, zone, now)} at the latest</dd>
            <dt className="text-soft">Where</dt>
            <dd className="whitespace-pre-line">
              {[shop.address, shop.phone].filter(Boolean).join("\n")}
            </dd>
          </dl>
          {rental.whatsapp && (
            <a
              href={rental.whatsapp}
              target="_blank"
              rel="noopener noreferrer"
              className={cx(buttonClass(), "mt-6")}
            >
              Write to them on WhatsApp
            </a>
          )}
        </section>
        <section className="flex flex-col gap-6">
          <AmountRows {...rental} />
          <Fees rental={rental} />
          {rental.upi_link && <UpiCode link={rental.upi_link} amount={to_pay} shop={shop.name} />}
          {rental.refunds.length > 0 && (
            <dl className="flex flex-col gap-1.5 border-t border-rule pt-4">
              {rental.refunds.map((refund) => (
                <AmountRow key={refund.id} name={REFUNDS[refund.status]}>
                  {rupees(refund.amount)}
                </AmountRow>
              ))}
            </dl>
          )}
          {rental.invoices.length + rental.agreements.length > 0 && (
            <p className="flex flex-wrap gap-x-4 gap-y-1">
              {rental.agreements.map((agreement) => (
                <Link
                  key={agreement.id}
                  href={`/rental/${token}/agreement/${agreement.id}`}
                  className="font-semibold underline underline-offset-3"
                >
                  What you signed
                </Link>
              ))}
              {rental.invoices.map((invoice) => (
                <Link
                  key={invoice.id}
                  href={`/rental/${token}/invoice/${invoice.id}`}
                  className="font-semibold underline underline-offset-3"
                >
                  Invoice {invoice.number}
                </Link>
              ))}
            </p>
          )}
        </section>
      </main>
    </>
  );
}

const HEADLINES: Record<Rental["status"], (rental: Rental) => string> = {
  HELD: ({ is_request }) => (is_request ? "We asked the shop" : "Your items are waiting"),
  CONFIRMED: () => "It's yours",
  OUT: () => "Have fun with it",
  BACK: () => "Everything is back",
  CLOSED: ({ to_pay }) => (to_pay > 0 ? "One thing is still open" : "All done"),
  CANCELLED: () => "Cancelled",
  EXPIRED: () => "This took too long",
};

const REFUNDS: Record<Schemas["RefundStatus"], string> = {
  PENDING: "On its way back to you",
  BY_HAND: "Waiting for you at the shop",
  DONE: "Paid back to you",
  FAILED: "Will be paid back to you",
};

function explanationOf(rental: Rental, now: number): string {
  const { shop, status, starts_at, ends_at, held_until, to_pay, is_request } = rental;
  const zone = shop.timezone;
  const open = to_pay > 0 ? ` ${rupees(to_pay)} is still open.` : "";
  const waits = rental.refunds.some((refund) => refund.status === "BY_HAND");
  switch (status) {
    case "HELD": {
      if (is_request) {
        return `${shop.name} answers within a day, and keeps your items until then. You pay when you pick them up.`;
      }
      const left = Date.parse(held_until) - now;
      return left > 0
        ? `They're kept for you for another ${duration(left)}. Pay ${rupees(to_pay)} to make them yours.`
        : "The time to pay is over. If you've just paid, this page updates in a moment.";
    }
    case "CONFIRMED": {
      const sign = rental.can_sign
        ? " Sign the agreement now, and you don't have to wait then."
        : "";
      return `Pick it up from ${dateTime(starts_at, zone, now)}. Please bring an ID.${open}${sign}`;
    }
    case "OUT":
      return Date.parse(ends_at) < now
        ? "It should have been back by now. Every day costs the price of another day."
        : `Bring it back by ${dateTime(ends_at, zone, now)}. We're open until ${hourText(shop.closes_at)}.${open}`;
    case "BACK":
      return "We're checking the items. Then your deposit goes back to you.";
    case "CLOSED":
      return to_pay > 0
        ? `The deposit didn't cover everything. ${rupees(to_pay)} is still to be paid.`
        : `Thanks for renting from ${shop.name}.`;
    case "CANCELLED":
      if (waits) {
        return `${shop.name} gives you your money back in person.`;
      }
      return rental.refunds.length > 0
        ? "Your money is on its way back. It takes a few days to arrive."
        : "Nothing was paid, so there's nothing to pay back.";
    case "EXPIRED":
      return rental.refunds.length > 0
        ? "Your payment came after someone else got the items. All of it goes back to you."
        : is_request
          ? `${shop.name} didn't answer in time. Call them, or try other days.`
          : "Nobody paid within 15 minutes, so others can rent these items again.";
  }
}

function Fees({ rental: { late_fee, damage_fee, fee_gst, fee_rounding } }: { rental: Rental }) {
  const rows = [
    { name: "Brought back late", amount: late_fee },
    { name: "Damage", amount: damage_fee },
    { name: "GST on the late fee", amount: fee_gst },
    { name: "Rounding of the fee", amount: fee_rounding },
  ].filter(({ amount }) => amount !== 0);
  return rows.length > 0 ? (
    <dl className="flex flex-col gap-1.5 border-t border-rule pt-4">
      {rows.map(({ name, amount }) => (
        <AmountRow key={name} name={name}>
          {signed(amount)}
        </AmountRow>
      ))}
    </dl>
  ) : null;
}

type UpiProps = { link: string; amount: number; shop: string };

/** A phone opens its UPI app with the link. Anyone else scans the code with one. */
function UpiCode({ link, amount, shop }: UpiProps) {
  return (
    <div className="flex flex-col gap-4 rounded-lg bg-paper p-5 ring-1 ring-rule">
      <h2 className="text-base font-semibold">Pay {rupees(amount)} by UPI</h2>
      <QrCode text={link} label={`UPI code for ${rupees(amount)}`} className="size-44" />
      <a href={link} className={cx(buttonClass("main"), "sm:hidden")}>
        Open your UPI app
      </a>
      <p className="text-soft">
        {shop} sees it in their bank, and then writes it down here. So it can take a while until
        this page says that you paid.
      </p>
    </div>
  );
}

type ButtonProps = { token: string; rental: Rental };

function PayButton({ token, rental, onPaid }: ButtonProps & { onPaid: (rental: Rental) => void }) {
  const confirm = useMutation({
    mutationFn: (proof: Proof) =>
      unwrap(
        api.POST("/api/v1/rental-links/{token}/paid/", {
          params: { path: { token } },
          body: proof,
        }),
      ),
    onSuccess: onPaid,
  });
  const payment = usePayment(token, rental, confirm.mutate);
  const error = confirm.error ?? payment.error;
  return (
    <div className="flex flex-col gap-3">
      <Button
        look="main"
        busy={payment.isStarting || confirm.isPending}
        onClick={payment.start}
        className="self-start"
      >
        Pay {rupees(rental.to_pay)}
      </Button>
      <FormError>{error && messageOf(error)}</FormError>
    </div>
  );
}

function CancelButton({
  token,
  rental,
  onCancelled,
}: ButtonProps & { onCancelled: (rental: Rental) => void }) {
  const [isAsking, setIsAsking] = useState(false);
  const cancel = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/rental-links/{token}/cancel/", { params: { path: { token } } })),
    onSuccess: (next) => {
      setIsAsking(false);
      onCancelled(next);
    },
  });
  const { cancellation_fee: fee, status, shop } = rental;
  return (
    <>
      <Button look="onWall" onClick={() => setIsAsking(true)}>
        Cancel
      </Button>
      <Dialog
        open={isAsking}
        onOpenChange={setIsAsking}
        title="Cancel this rental?"
        description={
          status === "HELD" || rental.to_pay === rental.total
            ? "Nothing was paid yet, so it costs nothing."
            : fee > 0
              ? `It's less than ${shop.free_cancellation_hours} hours before the pickup, so ${rupees(fee)} and the GST on it stay with ${shop.name}. The rest goes back to you.`
              : "You get everything back."
        }
      >
        <FormError>{cancel.isError && messageOf(cancel.error)}</FormError>
        <DialogButtons>
          <Button onClick={() => setIsAsking(false)}>Keep it</Button>
          <Button look="danger" busy={cancel.isPending} onClick={() => cancel.mutate()}>
            Cancel the rental
          </Button>
        </DialogButtons>
      </Dialog>
    </>
  );
}

/** Starts with the server's clock, so both write the same text. */
function useClock(startedAt: number): number {
  const [now, setNow] = useState(startedAt);
  useEffect(() => {
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 10_000);
    return () => clearInterval(timer);
  }, []);
  return now;
}
