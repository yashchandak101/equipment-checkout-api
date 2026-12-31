import type { Metadata } from "next";
import { unwrap } from "@/api/problem";
import { serverApi } from "@/api/server";
import { missing } from "@/api/shop";
import { Providers } from "@/components/shell/providers";
import { RentalScreen } from "@/screens/shop/rental-screen";

// The address is the key to someone's rental, so it stays out of search engines and other sites.
export const metadata: Metadata = {
  title: "Your rental",
  robots: { index: false },
  referrer: "no-referrer",
};

type Props = { params: Promise<{ token: string }> };

export default async function Page({ params }: Props) {
  const { token } = await params;
  const rental = await unwrap(
    (await serverApi()).GET("/api/v1/rental-links/{token}/", { params: { path: { token } } }),
  ).catch(missing);
  return (
    <Providers>
      <RentalScreen token={token} initial={rental} startedAt={Date.now()} />
    </Providers>
  );
}
