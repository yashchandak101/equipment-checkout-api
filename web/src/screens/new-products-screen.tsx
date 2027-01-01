"use client";

import { useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, type KeyboardEvent, memo, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { FormError, Input, Select } from "@/components/ui/field";
import { Nothing, PageHeader } from "@/components/ui/page";
import { cx } from "@/lib/cx";
import { toField } from "@/lib/money";
import { RATES, readPrices, tagsText, USUAL_RATE } from "@/lib/shelf";

type Unpriced = Schemas["Unpriced"];
const AMOUNTS = [
  { field: "daily_price", name: "₹ a day" },
  { field: "weekly_price", name: "₹ a week" },
  { field: "deposit", name: "₹ deposit" },
  { field: "worth", name: "₹ for a new one" },
] as const;
const COLUMNS = "lg:grid-cols-[minmax(0,1fr)_repeat(5,7rem)]";

/** Everything that customers can't rent yet, with a place for its price. */
export function NewProductsScreen() {
  const router = useRouter();
  const { data: shelf } = useSuspenseQuery(queries.shelf());
  // If the shop has the same thing already, its prices are there from the start.
  const [count, setCount] = useState(shelf.things.filter(({ prices }) => prices).length);
  const [wrong, setWrong] = useState<Record<string, string>>({});
  const save = useChange({
    run: (products: Schemas["PricedRequest"][]) =>
      unwrap(api.POST("/api/v1/products/many/", { body: { products } })),
    success: ({ length }) => `${thingsText(length)} in your shop now.`,
    onDone: () => {
      setCount(0);
      if (shelf.more === 0) {
        router.push("/shop");
      }
    },
  });
  const read = (form: HTMLFormElement) => readPrices(shelf.things, new FormData(form));
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const filled = read(event.currentTarget);
    setWrong(filled.wrong);
    const [first] = Object.keys(filled.wrong);
    if (first) {
      fieldOf(event.currentTarget, first)?.focus();
    } else if (filled.products.length > 0) {
      save.mutate(filled.products);
    }
  };

  return (
    <>
      <p className="mb-3">
        <Link href="/shop" className="text-soft underline-offset-3 hover:underline">
          Shop
        </Link>
      </p>
      <PageHeader
        title="What isn't for rent yet"
        lead="Write down what a day costs, and leave out what you don't rent out. Things with the same name become one product. GST is 18% for most of them, and 5% for drones."
      />
      {shelf.things.length === 0 ? (
        <Nothing>Everything that you have is in your shop.</Nothing>
      ) : (
        <form
          onSubmit={submit}
          onInput={(event) => setCount(read(event.currentTarget).products.length)}
          onKeyDown={goDown}
        >
          <Things things={shelf.things} wrong={wrong} />
          <div className="sticky bottom-14 mt-6 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-rule bg-bench py-3 lg:bottom-0">
            <div className="flex flex-col gap-2">
              <p aria-live="polite">
                {count === 0 ? "Nothing has a price yet." : `${thingsText(count)} ready.`}
                {shelf.more > 0 && ` There are ${shelf.more} others, which come afterwards.`}
              </p>
              <FormError>{save.isError && messageOf(save.error)}</FormError>
            </div>
            <Button type="submit" look="main" busy={save.isPending} disabled={count === 0}>
              Put {count > 1 ? "them" : "it"} in the shop
            </Button>
          </div>
        </form>
      )}
    </>
  );
}

const thingsText = (count: number) => (count === 1 ? "1 product is" : `${count} products are`);

const fieldOf = (form: HTMLFormElement, name: string): HTMLInputElement | null => {
  const field = form.elements.namedItem(name);
  return field instanceof HTMLInputElement ? field : null;
};

/** Enter goes to the next thing, like in a spreadsheet. */
function goDown(event: KeyboardEvent<HTMLFormElement>) {
  const { target, key, currentTarget: form } = event;
  if (key !== "Enter" || !(target instanceof HTMLInputElement)) {
    return;
  }
  event.preventDefault();
  const [row, field] = target.name.split(".");
  const next = fieldOf(form, `${Number(row) + 1}.${field}`);
  next?.focus();
  next?.select();
}

type ThingsProps = { things: Unpriced[]; wrong: Record<string, string> };

/** The browser keeps what people type here. With hundreds of fields, React would be too slow. */
const Things = memo(function Things({ things, wrong }: ThingsProps) {
  const { data: categories } = useSuspenseQuery(queries.categories());
  const nameOf = (slug: string) => categories.find((one) => one.slug === slug)?.name ?? slug;
  return (
    <>
      <div aria-hidden className={cx("hidden gap-x-3 pb-2 text-xs text-soft lg:grid", COLUMNS)}>
        <span />
        {[...AMOUNTS.map(({ name }) => name), "GST"].map((name) => (
          <span key={name}>{name}</span>
        ))}
      </div>
      <ul>
        {things.map(({ name, category, asset_tags, prices }, index) => (
          <li
            key={asset_tags[0]}
            className={cx(
              "grid grid-cols-2 items-start gap-3 border-t border-rule py-3 sm:grid-cols-3",
              COLUMNS,
            )}
          >
            <div className="col-span-full lg:col-span-1 lg:pt-2">
              <p className="font-semibold">{name}</p>
              <p className="text-soft">
                {nameOf(category)}, {tagsText(asset_tags)}
              </p>
              {prices && <p>Your shop has this already, so they join it.</p>}
            </div>
            {AMOUNTS.map(({ field, name: label }) => {
              const problem = wrong[`${index}.${field}`];
              return (
                <label key={field} className="flex flex-col gap-1.5">
                  <span className="text-xs text-soft lg:sr-only">
                    {label}
                    <span className="sr-only"> for {name}</span>
                  </span>
                  <Input
                    name={`${index}.${field}`}
                    inputMode="decimal"
                    autoComplete="off"
                    defaultValue={toField(prices?.[field] ?? null)}
                    aria-invalid={problem ? true : undefined}
                  />
                  {problem && (
                    <span className="text-xs font-semibold text-late-ink">{problem}</span>
                  )}
                </label>
              );
            })}
            <label className="flex flex-col gap-1.5">
              <span className="text-xs text-soft lg:sr-only">
                GST<span className="sr-only"> for {name}</span>
              </span>
              <Select
                name={`${index}.gst_percent`}
                defaultValue={prices?.gst_percent ?? USUAL_RATE}
              >
                {RATES.map(({ percent }) => (
                  <option key={percent} value={percent}>
                    {percent === 0 ? "No GST" : `${percent}%`}
                  </option>
                ))}
              </Select>
            </label>
          </li>
        ))}
      </ul>
    </>
  );
});
