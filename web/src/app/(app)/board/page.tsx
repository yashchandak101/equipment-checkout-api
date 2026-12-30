import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { BoardScreen } from "@/screens/board-screen";

export const metadata: Metadata = { title: "Board" };

export default function Page() {
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchQuery(queries.board()),
        cache.prefetchInfiniteQuery(queries.checkOuts({ late: true })),
        cache.prefetchInfiniteQuery(queries.bookings({ status: "ACTIVE" })),
      ]}
    >
      <BoardScreen />
    </Prefetched>
  );
}
