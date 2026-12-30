import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { PeopleScreen } from "@/screens/people-screen";

export const metadata: Metadata = { title: "People" };

export default function Page() {
  return (
    <Prefetched
      load={(cache, queries) => [cache.fetchInfiniteQuery(queries.people({ is_active: true }))]}
    >
      <PeopleScreen />
    </Prefetched>
  );
}
