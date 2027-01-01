"use client";

import { useRouter } from "next/navigation";
import {
  type ChangeEvent,
  type FormEvent,
  useEffect,
  useRef,
  useState,
  useTransition,
} from "react";
import type { Schemas } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { addDays, dayText, isDay, today } from "@/lib/days";
import { lastDays, rememberDays } from "@/lib/last-days";
import { isClosed, nextOpenDay } from "@/lib/open-days";
import { type Chosen, shopAddress } from "@/lib/shop-address";

type Props = { shop: Schemas["ShopFront"]; chosen: Chosen; page?: string; hasSearch?: boolean };

/**
 * Its fields have the names that the address uses. So on a slow phone, it already works before this
 * program has arrived: the browser goes to the same address by itself.
 */
export function DaysForm({ shop, chosen, page = "", hasSearch }: Props) {
  const router = useRouter();
  const [isLoading, start] = useTransition();
  const first = today(shop.timezone);
  const [from, setFrom] = useState(chosen.from ?? "");

  const form = useRef<HTMLFormElement>(null);
  const address = shopAddress(shop.slug, chosen, page);
  const shown = useRef(address);
  useEffect(() => {
    // Someone went back, and the page shows other days. So the fields have to do that too.
    if (shown.current !== address) {
      shown.current = address;
      form.current?.reset();
      setFrom(chosen.from ?? "");
      for (const field of form.current?.querySelectorAll<HTMLInputElement>("[type=date]") ?? []) {
        field.setCustomValidity("");
      }
    }
  }, [address, chosen.from]);

  // Someone picked days and tapped on a product before the page with these days had arrived. Or
  // they came back to the shop from somewhere else.
  useEffect(() => {
    const last = chosen.from ? null : lastDays(shop.slug, first);
    if (last) {
      router.replace(shopAddress(shop.slug, { ...chosen, ...last }, page), { scroll: false });
    }
  }, [chosen, first, page, router, shop.slug]);

  const show = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const read = (name: keyof Chosen) => String(fields.get(name) ?? chosen[name] ?? "").trim();
    const days = { from: read("from"), until: read("until") };
    rememberDays(shop.slug, days);
    const wanted = { ...chosen, ...days, q: read("q") };
    start(() => router.push(shopAddress(shop.slug, wanted, page)));
  };
  /** The browser says it when they go on, next to the field. */
  const check = (field: HTMLInputElement) => {
    const isShut = isDay(field.value) && isClosed(shop, field.value);
    field.setCustomValidity(
      isShut ? `The shop is closed on ${dayText(field.value)}. Pick another day to come.` : "",
    );
  };
  const setFirst = ({ target: field }: ChangeEvent<HTMLInputElement>) => {
    const day = field.value;
    setFrom(day);
    check(field);
    // Whoever picks a later start wants a later end too.
    const end = field.form?.elements.namedItem("until");
    if (isDay(day) && end instanceof HTMLInputElement && (!end.value || end.value < day)) {
      end.value = nextOpenDay(shop, addDays(day, 1));
      check(end);
    }
  };

  return (
    <form
      ref={form}
      onSubmit={show}
      className="flex flex-wrap items-end gap-3 text-ink [&_label>span]:text-enamel"
    >
      <label className="flex flex-col gap-1.5">
        <span className="font-semibold">Pick up</span>
        <Input
          name="from"
          type="date"
          required
          min={first}
          max={addDays(first, 180)}
          defaultValue={chosen.from}
          onChange={setFirst}
        />
      </label>
      <label className="flex flex-col gap-1.5">
        <span className="font-semibold">Bring back</span>
        <Input
          name="until"
          type="date"
          required
          min={from || first}
          max={addDays(from || first, shop.longest_rental_days - 1)}
          defaultValue={chosen.until}
          onChange={(event) => check(event.target)}
        />
      </label>
      {hasSearch && (
        <label className="flex min-w-44 grow flex-col gap-1.5 sm:max-w-64">
          <span className="font-semibold">Looking for</span>
          <Input name="q" type="search" defaultValue={chosen.q} placeholder="Camera, lens, light" />
        </label>
      )}
      {chosen.category && <input type="hidden" name="category" value={chosen.category} />}
      <Button type="submit" look="main" busy={isLoading}>
        {hasSearch ? "Show what's free" : "Check these days"}
      </Button>
    </form>
  );
}
