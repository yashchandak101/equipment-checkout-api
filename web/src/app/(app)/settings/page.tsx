import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { SettingsScreen } from "@/screens/settings-screen";

export const metadata: Metadata = { title: "Settings" };

export default function Page() {
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchQuery(queries.categories()),
        cache.prefetchQuery(queries.locations()),
        cache.prefetchQuery(queries.paymentAccount()),
        cache.prefetchInfiniteQuery(queries.apiKeys()),
        cache.prefetchInfiniteQuery(queries.webhooks()),
      ]}
    >
      <SettingsScreen />
    </Prefetched>
  );
}
