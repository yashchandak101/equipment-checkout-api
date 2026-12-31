"use client";

import { Button } from "@/components/ui/button";
import type { CartLine } from "./cart";
import { useCart } from "./cart";

type Props = { line: Omit<CartLine, "quantity">; most: number | null; look?: "main" | "plain" };

/** "Add", and then how many. */
export function Quantity({ line, most, look = "main" }: Props) {
  const { quantityOf, put } = useCart();
  const quantity = quantityOf(line.product);
  const change = (by: number) => put({ ...line, quantity: quantity + by });
  if (quantity === 0) {
    return (
      <Button look={look} disabled={most === 0} onClick={() => change(1)}>
        {most === 0 ? "Not free" : "Add"}
        <span className="sr-only"> {line.name}</span>
      </Button>
    );
  }
  const step = "grid size-10 cursor-pointer place-items-center text-lg hover:bg-bench";
  return (
    <fieldset
      aria-label={`How many of ${line.name}`}
      className="flex items-center overflow-hidden rounded-md bg-paper ring-1 ring-[#9fb2ac] ring-inset"
    >
      <button type="button" aria-label="One less" onClick={() => change(-1)} className={step}>
        −
      </button>
      <output className="figures w-8 text-center font-semibold">{quantity}</output>
      <button
        type="button"
        aria-label="One more"
        disabled={most !== null && quantity >= most}
        onClick={() => change(1)}
        className={`${step} disabled:cursor-default disabled:opacity-40`}
      >
        +
      </button>
    </fieldset>
  );
}
