import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { RentalDetailScreen } from "@/screens/rental-detail-screen";

type Props = { params: Promise<{ reference: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `Rental ${(await params).reference}` };
}

export default async function Page({ params }: Props) {
  const { reference } = await params;
  return (
    <Prefetched load={(cache, queries) => [cache.fetchQuery(queries.rental(reference))]}>
      <RentalDetailScreen reference={reference} />
    </Prefetched>
  );
}
