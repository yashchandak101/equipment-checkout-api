"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { buttonClass } from "@/components/ui/button";
import { shopAddress } from "@/lib/shop-address";
import { useCart } from "./cart";

/** The chosen days stay, wherever someone goes in the shop. */
export function ShopHeader({ shop, name }: { shop: string; name: string }) {
  const { lines } = useCart();
  const query = useSearchParams();
  const isAtCheckout = usePathname().endsWith("/checkout");
  const chosen = { from: query.get("from") ?? "", until: query.get("until") ?? "" };
  const count = lines.reduce((total, { quantity }) => total + quantity, 0);
  return (
    <header className="border-b border-rule bg-paper">
      <div className="mx-auto flex min-h-16 max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-8">
        <Link href={shopAddress(shop, chosen)} className="title text-lg">
          {name}
        </Link>
        {count === 0 && <span className="text-soft">Nothing picked yet</span>}
        {count > 0 && !isAtCheckout && (
          <Link href={shopAddress(shop, chosen, "/checkout")} className={buttonClass("main")}>
            Rent {count === 1 ? "1 item" : `${count} items`}
          </Link>
        )}
      </div>
    </header>
  );
}
