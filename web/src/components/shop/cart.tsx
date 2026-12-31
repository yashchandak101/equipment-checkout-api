"use client";

import { createContext, type ReactNode, use, useMemo, useSyncExternalStore } from "react";
import type { Schemas } from "@/api/queries";

export type CartLine = {
  product: string;
  name: string;
  shape: Schemas["Shape"];
  quantity: number;
};

type Cart = {
  lines: CartLine[];
  quantityOf: (product: string) => number;
  put: (line: CartLine) => void;
  clear: () => void;
};

const CartContext = createContext<Cart | null>(null);
const listeners = new Set<() => void>();
const NOTHING = "[]";

/** What someone picked stays in their browser. The shop only hears about it when they rent. */
export function CartProvider({ shop, children }: { shop: string; children: ReactNode }) {
  const key = `kitroom-cart-${shop}`;
  const saved = useSyncExternalStore(
    subscribe,
    () => read(key),
    () => NOTHING,
  );
  const cart = useMemo<Cart>(() => {
    const lines = JSON.parse(saved) as CartLine[];
    const save = (next: CartLine[]) => {
      write(key, JSON.stringify(next));
    };
    return {
      lines,
      quantityOf: (product) => lines.find((line) => line.product === product)?.quantity ?? 0,
      put: (line) => {
        const isNew = !lines.some(({ product }) => product === line.product);
        const next = isNew
          ? [...lines, line]
          : lines.map((other) => (other.product === line.product ? line : other));
        save(next.filter(({ quantity }) => quantity > 0));
      },
      clear: () => save([]),
    };
  }, [saved, key]);
  return <CartContext value={cart}>{children}</CartContext>;
}

export function useCart(): Cart {
  const cart = use(CartContext);
  if (!cart) {
    throw new Error("useCart only works in a shop");
  }
  return cart;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  // Another tab changed it.
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

/** Private windows can refuse to keep anything. Then the cart lasts as long as the page. */
const memory = new Map<string, string>();

function read(key: string): string {
  try {
    return localStorage.getItem(key) ?? NOTHING;
  } catch {
    return memory.get(key) ?? NOTHING;
  }
}

function write(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    memory.set(key, value);
  }
  for (const listener of listeners) {
    listener();
  }
}
