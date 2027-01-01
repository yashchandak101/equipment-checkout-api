import type { Metadata } from "next";
import Link from "next/link";
import { cache } from "react";
import { unwrap } from "@/api/problem";
import { serverApi } from "@/api/server";
import { loadShop, missing } from "@/api/shop";
import { DaysForm } from "@/components/shop/days-form";
import { FreeDays } from "@/components/shop/free-days";
import { Quantity } from "@/components/shop/quantity";
import { PhotoRow } from "@/components/shop/shop-photos";
import { KitPegs, StockPegs } from "@/components/shop/stock-pegs";
import { countDays, daysText, isDay } from "@/lib/days";
import { env } from "@/lib/env";
import { countOf, oneByOne } from "@/lib/kits";
import { listText } from "@/lib/lists";
import { rupees } from "@/lib/money";
import { type Chosen, shopAddress } from "@/lib/shop-address";

type Props = {
  params: Promise<{ shop: string; product: string }>;
  searchParams: Promise<Chosen>;
};

const load = cache(async (shop: string, product: string) =>
  unwrap(
    (await serverApi()).GET("/api/v1/shops/{shop}/products/{product}/", {
      params: { path: { shop, product } },
    }),
  ).catch(missing),
);

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { shop, product } = await params;
  const { offer } = await load(shop, product);
  const title = `Rent a ${offer.name}`;
  const description = offer.description || `${offer.name} for ${rupees(offer.daily_price)} a day.`;
  const [photo] = offer.photos;
  // That's what a link looks like when someone sends it to a friend.
  const images = photo ? [`${env.webUrl}${photo.large_url}`] : [];
  return { title, description, openGraph: { title, description, type: "website", images } };
}

export default async function Page({ params, searchParams }: Props) {
  const { shop: slug, product } = await params;
  const [shop, { offer, calendar }] = await Promise.all([loadShop(slug), load(slug, product)]);
  const chosen = await searchParams;
  const { from, until } = chosen;
  const hasDays = isDay(from) && isDay(until) && until >= from;
  const wanted = hasDays ? calendar.filter(({ day }) => day >= from && day <= until) : [];
  const free = wanted.length > 0 ? Math.min(...wanted.map((row) => row.free)) : null;
  const isKit = offer.contents.length > 0;
  const alone = oneByOne(offer.contents);

  return (
    <>
      <div className="pegboard">
        <div className="mx-auto max-w-6xl px-4 py-10 sm:px-8">
          <h1 className="title mb-8 text-3xl sm:text-5xl">{offer.name}</h1>
          {offer.photos.length > 0 ? (
            <PhotoRow photos={offer.photos} name={offer.name} isFree={(free ?? offer.total) > 0} />
          ) : isKit ? (
            <KitPegs
              contents={offer.contents}
              isFree={(free ?? offer.total) > 0}
              size="size-14 sm:size-24"
            />
          ) : (
            <StockPegs
              shape={offer.shape}
              total={offer.total}
              free={free}
              size="size-20 sm:size-28"
            />
          )}
          <div className="mt-8">
            <DaysForm shop={shop} chosen={chosen} page={`/${product}`} />
          </div>
        </div>
      </div>
      <div className="mx-auto grid max-w-6xl gap-10 px-4 pt-10 sm:px-8 lg:grid-cols-[1fr_1.2fr]">
        <section aria-label="Price">
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-base">
            <dt className="text-soft">A day</dt>
            <dd className="figures font-semibold">
              {rupees(offer.daily_price)}
              {alone > offer.daily_price && (
                <span className="font-normal text-soft">
                  , instead of {rupees(alone)} one by one
                </span>
              )}
            </dd>
            {offer.weekly_price && (
              <>
                <dt className="text-soft">A week</dt>
                <dd className="figures font-semibold">{rupees(offer.weekly_price)}</dd>
              </>
            )}
            <dt className="text-soft">Deposit</dt>
            <dd className="figures">{rupees(offer.deposit)}, paid back at the end</dd>
            {offer.parts.length > 0 && (
              <>
                <dt className="text-soft">With it</dt>
                <dd>{listText(offer.parts)}</dd>
              </>
            )}
          </dl>
          {offer.description && (
            <p className="mt-6 max-w-prose text-base whitespace-pre-line">{offer.description}</p>
          )}
          {isKit && (
            <div className="mt-8">
              <h2 className="title mb-3 text-xl">What's in it</h2>
              <ul className="border-b border-rule text-base">
                {offer.contents.map((one) => (
                  <li key={one.product} className="border-t border-rule py-2.5">
                    {one.in_shop ? (
                      <Link
                        href={shopAddress(slug, { from, until }, `/${one.product}`)}
                        prefetch={false}
                        className="underline underline-offset-3"
                      >
                        {countOf(one)}
                      </Link>
                    ) : (
                      countOf(one)
                    )}
                    {one.parts.length > 0 && (
                      <span className="block text-sm text-soft">With {listText(one.parts)}</span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="mt-8 flex flex-wrap items-center gap-4">
            <Quantity
              line={{ product: offer.slug, name: offer.name, shape: offer.shape }}
              most={free ?? offer.total}
            />
            {free !== null && hasDays && (
              <p aria-live="polite">
                {free === 0 ? "None are" : free === 1 ? "One is" : `${free} are`} free for these{" "}
                {daysText(countDays(from, until))}.
              </p>
            )}
          </div>
        </section>
        <FreeDays shop={shop} calendar={calendar} total={offer.total} from={from} until={until} />
      </div>
    </>
  );
}
