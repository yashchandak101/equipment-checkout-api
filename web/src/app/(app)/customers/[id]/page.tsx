import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Prefetched } from "@/api/prefetch";
import { CustomerScreen } from "@/screens/customer-screen";

export const metadata: Metadata = { title: "Customer" };

type Props = { params: Promise<{ id: string }> };

export default async function Page({ params }: Props) {
  const id = Number((await params).id);
  if (!Number.isSafeInteger(id)) {
    notFound();
  }
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchQuery(queries.customer(id)),
        cache.prefetchInfiniteQuery(queries.rentals({ customer: id })),
      ]}
    >
      <CustomerScreen id={id} />
    </Prefetched>
  );
}
