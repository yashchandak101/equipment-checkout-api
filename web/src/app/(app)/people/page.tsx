import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { PeopleScreen } from "@/screens/people-screen";

export const metadata: Metadata = { title: "People" };

type Props = { searchParams: Promise<{ q?: string }> };

export default async function Page({ searchParams }: Props) {
  const { q } = await searchParams;
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchInfiniteQuery(queries.people({ search: q, is_active: true })),
      ]}
    >
      <PeopleScreen key={q} initialSearch={q} />
    </Prefetched>
  );
}
