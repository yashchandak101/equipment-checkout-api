import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { unwrap } from "@/api/problem";
import { serverApi } from "@/api/server";
import { missing } from "@/api/shop";
import { type InvoiceContent, InvoiceSheet } from "@/components/shop/invoice-sheet";

export const metadata: Metadata = {
  title: "Invoice",
  robots: { index: false },
  referrer: "no-referrer",
};

type Props = { params: Promise<{ token: string; id: string }> };

export default async function Page({ params }: Props) {
  const { token, id } = await params;
  const rental = await unwrap(
    (await serverApi()).GET("/api/v1/rental-links/{token}/", { params: { path: { token } } }),
  ).catch(missing);
  const invoice = rental.invoices.find((row) => row.id === Number(id));
  if (!invoice) {
    notFound();
  }
  return (
    <InvoiceSheet
      number={invoice.number}
      date={invoice.created_at}
      timeZone={rental.shop.timezone}
      content={invoice.content as InvoiceContent}
    />
  );
}
