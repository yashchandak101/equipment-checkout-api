import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { BookingsScreen } from "@/screens/bookings-screen";

export const metadata: Metadata = { title: "Bookings" };

export default function Page() {
  return (
    <Prefetched
      load={(cache, queries) => [cache.fetchInfiniteQuery(queries.bookings({ status: "ACTIVE" }))]}
    >
      <BookingsScreen />
    </Prefetched>
  );
}
