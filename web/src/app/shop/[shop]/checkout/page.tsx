import type { Metadata } from "next";
import { loadShop } from "@/api/shop";
import type { Chosen } from "@/lib/shop-address";
import { CheckoutScreen } from "@/screens/shop/checkout-screen";

export const metadata: Metadata = { title: "Rent" };

type Props = { params: Promise<{ shop: string }>; searchParams: Promise<Chosen> };

export default async function Page({ params, searchParams }: Props) {
  const shop = await loadShop((await params).shop);
  return <CheckoutScreen shop={shop} chosen={await searchParams} />;
}
