import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { NewRentalScreen } from "@/screens/new-rental-screen";

export const metadata: Metadata = { title: "New rental" };

export default function Page() {
  return (
    <Prefetched load={(cache, queries) => [cache.fetchQuery(queries.shop())]}>
      <NewRentalScreen />
    </Prefetched>
  );
}
