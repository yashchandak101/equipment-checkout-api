import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { filtersFor, isView, RISKY } from "@/screens/check-out-views";
import { CheckOutsScreen } from "@/screens/check-outs-screen";

export const metadata: Metadata = { title: "Check-outs" };

export default async function Page({ searchParams }: PageProps<"/check-outs">) {
  const { show } = await searchParams;
  return (
    <Prefetched
      load={(cache, queries) => [
        show === RISKY
          ? cache.prefetchQuery(queries.lateWarnings())
          : cache.fetchInfiniteQuery(queries.checkOuts(filtersFor(isView(show) ? show : "out"))),
      ]}
    >
      <CheckOutsScreen />
    </Prefetched>
  );
}
