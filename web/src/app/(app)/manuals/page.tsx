import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { ManualsScreen } from "@/screens/manuals-screen";

export const metadata: Metadata = { title: "Manuals" };

type Props = { searchParams: Promise<{ q?: string }> };

export default async function Page({ searchParams }: Props) {
  const question = ((await searchParams).q ?? "").slice(0, 300);
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchInfiniteQuery(queries.documents()),
        ...(question ? [cache.fetchQuery(queries.passages(question))] : []),
      ]}
    >
      <ManualsScreen key={question} question={question} />
    </Prefetched>
  );
}
