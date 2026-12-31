import type { Metadata } from "next";
import { unwrap } from "@/api/problem";
import { serverApi } from "@/api/server";
import { missing } from "@/api/shop";
import { Providers } from "@/components/shell/providers";
import { PracticeBankScreen } from "@/screens/shop/practice-bank-screen";

export const metadata: Metadata = {
  title: "Practice bank",
  robots: { index: false },
  referrer: "no-referrer",
};

export default async function Page({ params }: { params: Promise<{ order: string }> }) {
  const { order } = await params;
  const details = await unwrap(
    (await serverApi()).GET("/api/v1/practice-bank/{order_number}/", {
      params: { path: { order_number: order } },
    }),
  ).catch(missing);
  return (
    <Providers>
      <PracticeBankScreen order={details} />
    </Providers>
  );
}
