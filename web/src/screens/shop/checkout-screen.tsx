"use client";

import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useRef, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { ShapeIcon } from "@/components/board/shapes";
import { AmountRows } from "@/components/shop/amounts";
import { useCart } from "@/components/shop/cart";
import { DaysForm } from "@/components/shop/days-form";
import { Quantity } from "@/components/shop/quantity";
import { Button, buttonClass } from "@/components/ui/button";
import { Field, FormError, Input, Select, TextArea } from "@/components/ui/field";
import { countDays, daysText, hourText, isDay, periodText } from "@/lib/days";
import { rupees } from "@/lib/money";
import { type Chosen, shopAddress } from "@/lib/shop-address";
import { STATE_CHOICES } from "@/lib/states";

type Props = { shop: Schemas["ShopFront"]; chosen: Chosen };

export function CheckoutScreen({ shop, chosen }: Props) {
  const { lines, clear } = useCart();
  const { from, until } = chosen;
  const router = useRouter();
  const [state, setState] = useState<Schemas["State"]>(shop.state);
  // One key for one rental, however often someone presses the button.
  const key = useRef(crypto.randomUUID());

  const wanted = lines.map(({ product, quantity }) => ({ product, quantity }));
  const isReady = isDay(from) && isDay(until) && wanted.length > 0;
  const order = { lines: wanted, first_day: from ?? "", last_day: until ?? "", state };
  const quote = useQuery({
    queryKey: ["quote", shop.slug, order],
    queryFn: () =>
      unwrap(
        api.POST("/api/v1/shops/{shop}/quote/", {
          params: { path: { shop: shop.slug } },
          body: order,
        }),
      ),
    enabled: isReady,
    placeholderData: keepPreviousData,
  });
  const rent = useMutation({
    mutationFn: (customer: Schemas["CustomerInputRequest"]) =>
      unwrap(
        api.POST("/api/v1/shops/{shop}/rentals/", {
          params: { path: { shop: shop.slug }, header: { "Idempotency-Key": key.current } },
          body: { ...order, customer },
        }),
      ),
    onSuccess: ({ token }) => {
      clear();
      router.push(`/rental/${token}#pay`);
    },
    onError: () => {
      // The next try can have other items or days, and then it's another rental.
      key.current = crypto.randomUUID();
    },
  });

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = (name: string) => String(form.get(name) ?? "").trim();
    rent.mutate({
      full_name: read("full_name"),
      email: read("email"),
      phone: read("phone"),
      address: read("address"),
      gstin: read("gstin").toUpperCase(),
    });
  };

  if (lines.length === 0 && !rent.isPending && !rent.isSuccess) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-16 sm:px-8">
        <h1 className="title text-3xl sm:text-4xl">Nothing picked yet</h1>
        <p className="mt-3 mb-6 text-base text-soft">Add something from the shop first.</p>
        <Link href={shopAddress(shop.slug, chosen)} className={buttonClass("main")}>
          See what there is
        </Link>
      </div>
    );
  }

  const problems = fieldsOf(rent.error);
  return (
    <>
      <div className="pegboard">
        <div className="mx-auto max-w-6xl px-4 py-9 sm:px-8">
          <h1 className="title mb-6 text-3xl sm:text-4xl">
            {isReady ? periodText(from, until) : "Which days?"}
          </h1>
          <DaysForm shop={shop} chosen={chosen} page="/checkout" />
        </div>
      </div>
      <div className="mx-auto grid max-w-6xl gap-x-14 gap-y-10 px-4 pt-10 sm:px-8 lg:grid-cols-[1.25fr_1fr]">
        <form onSubmit={submit} className="flex flex-col gap-5 max-lg:order-2">
          <h2 className="title text-xl">Who's renting?</h2>
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="Your name" error={problems.full_name}>
              {(control) => <Input {...control} name="full_name" required autoComplete="name" />}
            </Field>
            <Field label="Phone" error={problems.phone}>
              {(control) => (
                <Input {...control} name="phone" type="tel" required autoComplete="tel" />
              )}
            </Field>
          </div>
          <Field
            label="Email"
            hint="Your confirmation goes here, with a link to your rental."
            error={problems.email}
          >
            {(control) => (
              <Input {...control} name="email" type="email" required autoComplete="email" />
            )}
          </Field>
          <Field label="Address" error={problems.address}>
            {(control) => (
              <TextArea {...control} name="address" required autoComplete="street-address" />
            )}
          </Field>
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="State" hint={shop.charges_gst ? "It decides which GST applies." : null}>
              {(control) => (
                <Select
                  {...control}
                  value={state}
                  onChange={(event) => setState(event.target.value as Schemas["State"])}
                >
                  {STATE_CHOICES.map(({ code, name }) => (
                    <option key={code} value={code}>
                      {name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="GST number" hint="Only for companies." error={problems.gstin}>
              {(control) => <Input {...control} name="gstin" maxLength={15} />}
            </Field>
          </div>
          <FormError>{rent.isError && messageOf(rent.error)}</FormError>
          <Button
            type="submit"
            look="main"
            busy={rent.isPending || rent.isSuccess}
            disabled={!isReady || quote.isError}
            className="self-start"
          >
            {quote.data ? `Continue to pay ${rupees(quote.data.total)}` : "Continue to payment"}
          </Button>
          <p className="max-w-prose text-soft">
            Your items are kept for 15 minutes while you pay. Until {shop.free_cancellation_hours}{" "}
            hours before the pickup, cancelling costs nothing.
          </p>
        </form>

        <section aria-label="Your items" className="flex flex-col gap-6">
          <ul className="border-b border-rule">
            {lines.map((line) => (
              <li key={line.product} className="flex items-center gap-4 border-t border-rule py-3">
                <span className="grid size-12 shrink-0 place-items-center rounded-sm bg-wall">
                  <ShapeIcon shape={line.shape} className="size-9 text-enamel" />
                </span>
                <span className="grow">
                  <strong className="block font-semibold">{line.name}</strong>
                  <span className="figures text-soft">
                    {rentOf(quote.data, line.product) ?? ""}
                  </span>
                </span>
                <Quantity line={line} most={null} />
              </li>
            ))}
          </ul>
          {!isReady && <p className="text-soft">Choose your days to see what it costs.</p>}
          {quote.isError && <FormError>{messageOf(quote.error)}</FormError>}
          {isReady && quote.data && (
            <>
              <AmountRows {...quote.data} />
              <p className="text-soft">
                Pick it up from {hourText(shop.opens_at)} on the first day, and bring it back before{" "}
                {hourText(shop.closes_at)} on the last one. That's{" "}
                {daysText(countDays(from, until))}.
              </p>
            </>
          )}
        </section>
      </div>
    </>
  );
}

function rentOf(quote: Schemas["Quote"] | undefined, product: string): string | null {
  const line = quote?.lines.find((row) => row.product === product);
  return line ? rupees(line.rent) : null;
}

/** The API puts the customer's fields in a group of their own. */
function fieldsOf(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError)) {
    return {};
  }
  const customer = error.nested.customer ?? {};
  return Object.fromEntries(
    Object.entries(customer).map(([name, messages]) => [name, [messages].flat().join(" ")]),
  );
}
