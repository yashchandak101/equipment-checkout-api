"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState, useTransition } from "react";
import type { Schemas } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { controlClass } from "@/components/ui/field";
import { addDays, today } from "@/lib/days";
import { type Chosen, shopAddress } from "@/lib/shop-address";

type Props = { shop: Schemas["ShopFront"]; chosen: Chosen; page?: string; hasSearch?: boolean };

export function DaysForm({ shop, chosen, page = "", hasSearch }: Props) {
  const router = useRouter();
  const [isLoading, start] = useTransition();
  const first = today(shop.timezone);
  const [from, setFrom] = useState(chosen.from ?? "");
  const [until, setUntil] = useState(chosen.until ?? "");

  const show = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const q = String(new FormData(event.currentTarget).get("q") ?? chosen.q ?? "").trim();
    start(() => router.push(shopAddress(shop.slug, { ...chosen, from, until, q }, page)));
  };
  const setFirst = (day: string) => {
    setFrom(day);
    // Whoever picks a later start wants a later end too.
    if (day && (!until || until < day)) {
      setUntil(addDays(day, 1));
    }
  };

  return (
    <form
      onSubmit={show}
      className="flex flex-wrap items-end gap-3 text-ink [&_label>span]:text-enamel"
    >
      <label className="flex flex-col gap-1.5">
        <span className="font-semibold">Pick up</span>
        <input
          type="date"
          required
          min={first}
          max={addDays(first, 180)}
          value={from}
          onChange={(event) => setFirst(event.target.value)}
          className={controlClass}
        />
      </label>
      <label className="flex flex-col gap-1.5">
        <span className="font-semibold">Bring back</span>
        <input
          type="date"
          required
          min={from || first}
          max={addDays(from || first, shop.longest_rental_days - 1)}
          value={until}
          onChange={(event) => setUntil(event.target.value)}
          className={controlClass}
        />
      </label>
      {hasSearch && (
        <label className="flex min-w-44 grow flex-col gap-1.5 sm:max-w-64">
          <span className="font-semibold">Looking for</span>
          <input
            name="q"
            type="search"
            defaultValue={chosen.q}
            placeholder="Camera, lens, light"
            className={controlClass}
          />
        </label>
      )}
      <Button type="submit" look="main" busy={isLoading}>
        {hasSearch ? "Show what's free" : "Check these days"}
      </Button>
    </form>
  );
}
