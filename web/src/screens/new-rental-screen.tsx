"use client";

import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useState } from "react";
import { api } from "@/api/browser";
import { customerProblems, messageOf, unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { amountOf, PaymentFields } from "@/components/counter/payment-fields";
import { type Wanted, What } from "@/components/counter/what";
import { type Someone, Who } from "@/components/counter/who";
import { useHere, useNow } from "@/components/shell/context";
import { AmountRows } from "@/components/shop/amounts";
import { Button } from "@/components/ui/button";
import { Choices } from "@/components/ui/choices";
import { Field, FormError, Input } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/page";
import { addDays, countDays, daysText, dayText, hourText, isDay, today } from "@/lib/days";
import { listText } from "@/lib/lists";
import { rupees, toField, toPaise } from "@/lib/money";
import { isClosed } from "@/lib/open-days";

type Pays = "all" | "part" | "later";
const NOBODY: Omit<Someone, "state"> = {
  known: null,
  phone: "",
  full_name: "",
  email: "",
  address: "",
  gstin: "",
};
const USUAL = [
  { days: 1, name: "1 day" },
  { days: 2, name: "2 days" },
  { days: 3, name: "3 days" },
  { days: 7, name: "A week" },
];

/** For someone at the counter, or on the phone: what, until when, who, and how they pay. */
export function NewRentalScreen() {
  const router = useRouter();
  const { timeZone } = useHere();
  const now = useNow();
  const { data: shop } = useSuspenseQuery(queries.shop());
  const first = today(timeZone, now);
  const [from, setFrom] = useState(first);
  const [until, setUntil] = useState(addDays(first, 1));
  const [wanted, setWanted] = useState<Wanted[]>([]);
  const [someone, setSomeone] = useState<Someone>({ ...NOBODY, state: shop.state });
  const [discount, setDiscount] = useState("");
  const [deposit, setDeposit] = useState<string | null>(null);
  const [pays, setPays] = useState<Pays>("all");
  const [payment, setPayment] = useState({
    amount: "",
    provider: "cash" as Schemas["ByHand"],
    note: "",
  });

  const hasDays = isDay(from) && isDay(until) && from <= until;
  const closed = [...new Set([from, until])].filter((day) => isClosed(shop, day)).map(dayText);
  const off = discount.trim() ? toPaise(discount) : 0;
  const agreedDeposit = deposit?.trim() ? toPaise(deposit) : null;
  const isPriced = hasDays && wanted.length > 0 && off !== null;
  const order = {
    first_day: from,
    last_day: until,
    lines: wanted.map(({ product, quantity }) => ({ product, quantity })),
    state: someone.state,
    discount: off ?? 0,
    deposit: agreedDeposit,
  };
  const quote = useQuery({
    queryKey: ["rentals", "quote", order],
    queryFn: () => unwrap(api.POST("/api/v1/rentals/quote/", { body: order })),
    enabled: isPriced,
    placeholderData: keepPreviousData,
  });
  const price = isPriced ? quote.data : undefined;
  const total = price?.total ?? 0;
  const paysNow = pays === "all" ? total : pays === "part" ? amountOf(payment, total) : 0;

  const rent = useChange({
    run: (body: Schemas["CounterRentInputRequest"], key) =>
      unwrap(
        api.POST("/api/v1/rentals/", { body, params: { header: { "Idempotency-Key": key } } }),
      ),
    success: ({ customer_name }) => `Rented to ${customer_name}.`,
    onDone: ({ reference }) => {
      // Whoever scanned the items has them in their hand, so these are the ones to hand over.
      const scanned = wanted.flatMap(({ product, tags }) => tags.map((tag) => `${product}:${tag}`));
      const query = new URLSearchParams(scanned.map((one) => ["scanned", one]));
      router.push(`/rentals/${reference}${scanned.length > 0 ? `?${query}` : ""}`);
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!price || paysNow === null) {
      return;
    }
    const { known, state, ...details } = someone;
    rent.mutate({
      ...order,
      ...(known
        ? { customer_id: known.id }
        : { customer: { ...details, gstin: details.gstin.trim().toUpperCase() } }),
      payment:
        paysNow > 0
          ? { amount: paysNow, provider: payment.provider, note: payment.note.trim() }
          : null,
    });
  };
  const problems = customerProblems(rent.error);

  return (
    <>
      <p className="mb-3">
        <Link href="/rentals" className="text-soft underline-offset-3 hover:underline">
          Rentals
        </Link>
      </p>
      <PageHeader
        title="New rental"
        lead="For someone at the counter or on the phone. What you add here is gone for everyone else, online too."
      />
      <form
        onSubmit={submit}
        className="grid items-start gap-x-14 gap-y-10 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]"
      >
        <div className="flex flex-col gap-10">
          <Part title="When">
            <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
              <Field label="From">
                {(control) => (
                  <Input
                    {...control}
                    type="date"
                    required
                    min={first}
                    value={from}
                    onChange={({ target: { value } }) => {
                      setFrom(value);
                      if (isDay(value) && until < value) {
                        setUntil(value);
                      }
                    }}
                  />
                )}
              </Field>
              <Field label="Back on">
                {(control) => (
                  <Input
                    {...control}
                    type="date"
                    required
                    min={from || first}
                    value={until}
                    onChange={(event) => setUntil(event.target.value)}
                  />
                )}
              </Field>
              <Choices
                label="For how long"
                value={hasDays ? String(countDays(from, until)) : ""}
                onChange={(days) => isDay(from) && setUntil(addDays(from, Number(days) - 1))}
                choices={USUAL.map(({ days, name }) => ({ value: String(days), name }))}
              />
            </div>
            <p className="mt-2 text-soft">
              {hasDays
                ? `${daysText(countDays(from, until))}. It has to be back by ${hourText(shop.closes_at)} on the last one.`
                : "Pick both days."}
              {hasDays && closed.length > 0 && (
                <strong className="text-ink"> Your shop is closed on {listText(closed)}.</strong>
              )}
            </p>
          </Part>
          <Part title="What">
            {hasDays ? (
              <What from={from} until={until} wanted={wanted} onChange={setWanted} />
            ) : (
              <p className="text-soft">Pick the days first, to see what's free.</p>
            )}
          </Part>
          <Part title="Who">
            <Who value={someone} onChange={setSomeone} problems={problems} />
          </Part>
        </div>

        <section
          aria-label="Price and payment"
          className="flex flex-col gap-7 lg:sticky lg:top-8 lg:rounded-lg lg:bg-paper lg:p-6 lg:ring-1 lg:ring-rule"
        >
          {wanted.length === 0 ? (
            <p className="text-base text-soft">
              Add what they take along, and the price shows up here.
            </p>
          ) : (
            <ul>
              {wanted.map(({ product, name, quantity }) => (
                <li key={product} className="flex justify-between gap-4 py-1">
                  <span>{quantity > 1 ? `${quantity} × ${name}` : name}</span>
                  <span className="figures">
                    {rupees(price?.lines.find((line) => line.product === product)?.rent ?? 0)}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <div className={wanted.length > 0 ? "grid grid-cols-2 gap-4" : "hidden"}>
            <Field
              label="Discount, in rupees"
              error={off === null ? "An amount, such as 500." : undefined}
            >
              {(control) => (
                <Input
                  {...control}
                  inputMode="decimal"
                  value={discount}
                  onChange={(event) => setDiscount(event.target.value)}
                />
              )}
            </Field>
            <Field
              label="Deposit, in rupees"
              error={
                deposit?.trim() && agreedDeposit === null ? "An amount, such as 5000." : undefined
              }
            >
              {(control) => (
                <Input
                  {...control}
                  inputMode="decimal"
                  value={deposit ?? toField(price?.deposit ?? 0)}
                  onChange={(event) => setDeposit(event.target.value)}
                />
              )}
            </Field>
          </div>
          <FormError>{isPriced && quote.isError && messageOf(quote.error)}</FormError>
          {price && <AmountRows {...price} />}
          {total > 0 && (
            <div>
              <p className="mb-2 font-semibold">What do they pay now?</p>
              <Choices<Pays>
                label="What they pay now"
                value={pays}
                onChange={setPays}
                choices={[
                  { value: "all", name: `All ${rupees(total)}` },
                  { value: "part", name: "A part" },
                  { value: "later", name: "Nothing yet" },
                ]}
              />
              {pays !== "later" && (
                <PaymentFields
                  draft={pays === "all" ? { ...payment, amount: toField(total) } : payment}
                  onChange={(next) => {
                    setPayment(next);
                    // Whoever types another amount pays a part.
                    if (pays === "all" && next.amount !== toField(total)) {
                      setPays("part");
                    }
                  }}
                  owed={total}
                  about={`Rental from ${shop.legal_name || shop.slug}`}
                />
              )}
            </div>
          )}
          <FormError>
            {rent.isError && Object.keys(problems).length === 0 && messageOf(rent.error)}
          </FormError>
          <Button
            type="submit"
            look="main"
            busy={rent.isPending || rent.isSuccess}
            disabled={!price || quote.isError || paysNow === null || someone.known?.is_blocked}
          >
            {paysNow ? `Rent it, and take ${rupees(paysNow)}` : "Rent it"}
          </Button>
        </section>
      </form>
    </>
  );
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="title mb-3 text-xl">{title}</h2>
      {children}
    </section>
  );
}
