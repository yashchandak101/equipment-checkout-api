import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { NewProductsScreen } from "@/screens/new-products-screen";

export const metadata: Metadata = { title: "Set prices" };

export default function Page() {
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchQuery(queries.shelf()),
        cache.fetchQuery(queries.categories()),
      ]}
    >
      <NewProductsScreen />
    </Prefetched>
  );
}
