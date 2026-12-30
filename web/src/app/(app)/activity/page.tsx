import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { ActivityScreen } from "@/screens/activity-screen";

export const metadata: Metadata = { title: "Activity" };

export default function Page() {
  return (
    <Prefetched load={(cache, queries) => [cache.fetchInfiniteQuery(queries.activity({}))]}>
      <ActivityScreen />
    </Prefetched>
  );
}
