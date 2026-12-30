import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Prefetched } from "@/api/prefetch";
import { ItemScreen } from "@/screens/item-screen";

export const metadata: Metadata = { title: "Item" };

export default async function Page({ params }: PageProps<"/equipment/[id]">) {
  const id = Number((await params).id);
  if (!Number.isSafeInteger(id)) {
    notFound();
  }
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchQuery(queries.asset(id)),
        cache.prefetchQuery(queries.schedule(id)),
        cache.prefetchInfiniteQuery(queries.history(id)),
        cache.prefetchQuery(queries.categories()),
      ]}
    >
      <ItemScreen id={id} />
    </Prefetched>
  );
}
