import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { ShopScreen } from "@/screens/shop-screen";

export const metadata: Metadata = { title: "Shop" };

export default function Page() {
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchQuery(queries.shop()),
        cache.fetchQuery(queries.products()),
        cache.fetchQuery(queries.shelf()),
      ]}
    >
      <ShopScreen />
    </Prefetched>
  );
}
