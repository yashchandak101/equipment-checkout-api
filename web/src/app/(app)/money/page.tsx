import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { MoneyScreen } from "@/screens/money-screen";

export const metadata: Metadata = { title: "Money" };

export default function Page() {
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchQuery(queries.money()),
        cache.prefetchQuery(queries.cashBox()),
        cache.prefetchInfiniteQuery(queries.entries()),
      ]}
    >
      <MoneyScreen />
    </Prefetched>
  );
}
