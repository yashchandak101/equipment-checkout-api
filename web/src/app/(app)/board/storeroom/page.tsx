import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { StoreroomScreen } from "@/screens/storeroom-screen";

export const metadata: Metadata = { title: "Storeroom" };

export default async function Page({ searchParams }: PageProps<"/board/storeroom">) {
  const { item } = await searchParams;
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchQuery(queries.racks()),
        cache.fetchQuery(queries.board()),
      ]}
    >
      <StoreroomScreen startWith={Number(item) || null} />
    </Prefetched>
  );
}
