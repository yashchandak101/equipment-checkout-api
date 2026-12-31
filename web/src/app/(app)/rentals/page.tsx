import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { RentalsScreen } from "@/screens/rentals-screen";

export const metadata: Metadata = { title: "Rentals" };

export default function Page() {
  return (
    <Prefetched load={(cache, queries) => [cache.fetchInfiniteQuery(queries.rentals({}))]}>
      <RentalsScreen />
    </Prefetched>
  );
}
