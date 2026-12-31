import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { env } from "@/lib/env";
import { MapScreen } from "@/screens/map-screen";

export const metadata: Metadata = { title: "Map" };

export default async function Page({ searchParams }: PageProps<"/map">) {
  const { item } = await searchParams;
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchQuery(queries.map()),
        cache.prefetchQuery(queries.openAlerts()),
      ]}
    >
      <MapScreen startWith={Number(item) || null} streets={env.streets} />
    </Prefetched>
  );
}
