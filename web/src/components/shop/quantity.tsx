"use client";

import { Button } from "@/components/ui/button";
import { Stepper } from "@/components/ui/stepper";
import type { CartLine } from "./cart";
import { useCart } from "./cart";

type Props = { line: Omit<CartLine, "quantity">; most: number | null; look?: "main" | "plain" };

/** "Add", and then how many. */
export function Quantity({ line, most, look = "main" }: Props) {
  const { quantityOf, put } = useCart();
  const quantity = quantityOf(line.product);
  if (quantity === 0) {
    return (
      <Button look={look} disabled={most === 0} onClick={() => put({ ...line, quantity: 1 })}>
        {most === 0 ? "Not free" : "Add"}
        <span className="sr-only"> {line.name}</span>
      </Button>
    );
  }
  return (
    <Stepper
      label={`How many of ${line.name}`}
      value={quantity}
      most={most}
      onChange={(next) => put({ ...line, quantity: next })}
    />
  );
}
