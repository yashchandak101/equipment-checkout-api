import type { Metadata } from "next";
import type { ReactNode } from "react";
import { loadShop } from "@/api/shop";
import { Providers } from "@/components/shell/providers";
import { CartProvider } from "@/components/shop/cart";
import { ShopHeader } from "@/components/shop/shop-header";
import { hourText, today } from "@/lib/days";
import { closedText } from "@/lib/open-days";

type Props = { params: Promise<{ shop: string }>; children: ReactNode };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const shop = await loadShop((await params).shop);
  const description = shop.about || `Rent equipment from ${shop.name}.`;
  return {
    title: { default: `Rent from ${shop.name}`, template: `%s, ${shop.name}` },
    description,
    openGraph: { title: `Rent from ${shop.name}`, description, type: "website" },
  };
}

export default async function ShopLayout({ params, children }: Props) {
  const shop = await loadShop((await params).shop);
  return (
    <Providers>
      <CartProvider shop={shop.slug}>
        <ShopHeader shop={shop.slug} name={shop.name} />
        <main>{children}</main>
        <footer className="mt-20 border-t border-rule">
          <div className="mx-auto grid max-w-6xl gap-6 px-4 py-10 text-soft sm:grid-cols-3 sm:px-8">
            <p className="max-w-sm">{shop.about}</p>
            <address className="whitespace-pre-line not-italic">
              {[shop.address, shop.phone].filter(Boolean).join("\n")}
              {shop.whatsapp && (
                <a
                  href={shop.whatsapp}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="mt-2 block font-semibold text-ink underline underline-offset-3"
                >
                  Write to us on WhatsApp
                </a>
              )}
            </address>
            <p>
              Pick up and bring back between {hourText(shop.opens_at)} and{" "}
              {hourText(shop.closes_at)}. {closedText(shop, today(shop.timezone))}
            </p>
          </div>
        </footer>
      </CartProvider>
    </Providers>
  );
}
