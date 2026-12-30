import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { EquipmentScreen } from "@/screens/equipment-screen";

export const metadata: Metadata = { title: "Equipment" };

export default function Page() {
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchInfiniteQuery(queries.assets({})),
        cache.prefetchQuery(queries.categories()),
        cache.prefetchQuery(queries.locations()),
      ]}
    >
      <EquipmentScreen />
    </Prefetched>
  );
}
