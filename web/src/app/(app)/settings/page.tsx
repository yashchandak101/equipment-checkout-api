import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { env } from "@/lib/env";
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
      <SettingsScreen mcpUrl={env.mcpUrl} />
    </Prefetched>
  );
}
