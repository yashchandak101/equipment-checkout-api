import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { CustomersScreen } from "@/screens/customers-screen";

export const metadata: Metadata = { title: "Customers" };

export default function Page() {
  return (
    <Prefetched load={(cache, queries) => [cache.fetchInfiniteQuery(queries.customers({}))]}>
      <CustomersScreen />
    </Prefetched>
  );
}
