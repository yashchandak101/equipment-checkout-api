import type { Metadata } from "next";
import { unwrap } from "@/api/problem";
import { serverApi } from "@/api/server";
import { missing } from "@/api/shop";
import { SignedSheet } from "@/components/renting/agreement-text";

export const metadata: Metadata = {
  title: "Rental agreement",
  robots: { index: false },
  referrer: "no-referrer",
};

type Props = { params: Promise<{ token: string; id: string }> };

export default async function Page({ params }: Props) {
  const { token, id } = await params;
  const client = await serverApi();
  const [rental, agreement] = await Promise.all([
    unwrap(client.GET("/api/v1/rental-links/{token}/", { params: { path: { token } } })),
    unwrap(
      client.GET("/api/v1/rental-links/{token}/agreements/{agreement}/", {
        params: { path: { token, agreement: id } },
      }),
    ),
  ]).catch(missing);
  return <SignedSheet agreement={agreement} timeZone={rental.shop.timezone} />;
}
