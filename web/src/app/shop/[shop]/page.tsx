import Link from "next/link";
import { unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { serverApi } from "@/api/server";
import { loadShop } from "@/api/shop";
import { DaysForm } from "@/components/shop/days-form";
import { Quantity } from "@/components/shop/quantity";
import { PhotoCard } from "@/components/shop/shop-photos";
import { KitPegs, StockPegs } from "@/components/shop/stock-pegs";
import { FormError } from "@/components/ui/field";
import { cx } from "@/lib/cx";
import { countDays, daysText, isDay, periodText } from "@/lib/days";
import { insideText } from "@/lib/kits";
import { rupees } from "@/lib/money";
import { type Chosen, shopAddress } from "@/lib/shop-address";

type Props = { params: Promise<{ shop: string }>; searchParams: Promise<Chosen> };

export default async function Page({ params, searchParams }: Props) {
  const shop = await loadShop((await params).shop);
  const chosen = await searchParams;
  const { from, until, q, category } = chosen;
  const hasDays = isDay(from) && isDay(until);
  const query = { q, category, ...(hasDays ? { first_day: from, last_day: until } : {}) };
  const api = await serverApi();
  const load = (which: typeof query) =>
    unwrap(
      api.GET("/api/v1/shops/{shop}/products/", {
        params: { path: { shop: shop.slug }, query: which },
      }),
    );
  let problem = "";
  const offers = await load(query).catch((error: Error) => {
    // Days in the past, for example, from an old link. The shop is still worth looking at.
    problem = error.message;
    return load({ q, category });
  });

  const hasPhotos = offers.some(({ photos }) => photos.length > 0);

  return (
    <>
      <section className="pegboard">
        <div className="mx-auto max-w-6xl px-4 py-10 sm:px-8 sm:py-14">
          <h1 className="title max-w-2xl text-3xl sm:text-5xl">
            {hasDays && !problem ? `Free ${periodText(from, until)}` : "When do you need it?"}
          </h1>
          <p className="mt-3 mb-7 max-w-xl text-base">
            {hasDays && !problem
              ? `Prices are for ${daysText(countDays(from, until))}, before the deposit.`
              : "Pick your days, and see what's free and what it costs."}
          </p>
          <DaysForm shop={shop} chosen={chosen} hasSearch />
        </div>
      </section>
      <div className="mx-auto max-w-6xl px-4 pt-8 sm:px-8">
        <FormError>{problem}</FormError>
        <nav aria-label="Categories" className="mb-6 flex flex-wrap gap-1">
          {[{ slug: "", name: "Everything" }, ...shop.categories].map(({ slug, name }) => (
            <Link
              key={slug}
              href={shopAddress(shop.slug, { ...chosen, category: slug })}
              aria-current={slug === (category ?? "") ? "page" : undefined}
              className={cx(
                "rounded-md px-3 py-1.5",
                slug === (category ?? "")
                  ? "bg-ink font-semibold text-white"
                  : "text-soft hover:bg-enamel hover:text-ink",
              )}
            >
              {name}
            </Link>
          ))}
        </nav>
        {offers.length === 0 ? (
          <p className="border-t border-rule py-10 text-base text-soft">
            Nothing here matches{q ? ` "${q}"` : ""}. Try another word or category.
          </p>
        ) : (
          <ul className="grid gap-x-5 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
            {offers.map((offer) => (
              <Offer
                key={offer.slug}
                shop={shop.slug}
                offer={offer}
                chosen={chosen}
                height={hasPhotos ? "min-h-44" : undefined}
              />
            ))}
          </ul>
        )}
      </div>
    </>
  );
}

type OfferProps = {
  shop: string;
  offer: Schemas["Offer"];
  chosen: Chosen;
  height: string | undefined;
};

function Offer({ shop, offer, chosen: { from, until }, height }: OfferProps) {
  const { slug, name, shape, total, free, rent, daily_price, contents, photos } = offer;
  return (
    <li className="flex flex-col overflow-hidden rounded-lg bg-paper ring-1 ring-rule">
      {photos.length > 0 ? (
        <PhotoCard photos={photos} name={name} isFree={(free ?? total) > 0} />
      ) : contents.length > 0 ? (
        <KitPegs contents={contents} isFree={(free ?? total) > 0} height={height} />
      ) : (
        <StockPegs shape={shape} total={total} free={free} height={height} />
      )}
      <div className="flex grow flex-col gap-1 p-4">
        <h2 className="text-base font-semibold">
          <Link
            href={shopAddress(shop, { from, until }, `/${slug}`)}
            prefetch={false}
            className="underline-offset-3 hover:underline"
          >
            {name}
          </Link>
        </h2>
        {contents.length > 0 && <p>{insideText(contents)}</p>}
        <p className="text-soft">
          {free === null ? (total === 1 ? "We have one" : `We have ${total}`) : freeText(free)}
        </p>
        <div className="mt-auto flex items-center justify-between gap-3 pt-3">
          <p>
            <strong className="figures text-lg">{rupees(rent ?? daily_price)}</strong>
            {rent === null && <span className="text-soft"> a day</span>}
          </p>
          <Quantity line={{ product: slug, name, shape }} most={free ?? total} look="plain" />
        </div>
      </div>
    </li>
  );
}

const freeText = (free: number) =>
  free === 0 ? "None free on these days" : free === 1 ? "One is free" : `${free} are free`;
