"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type KeyboardEvent, useDeferredValue, useState } from "react";
import { queries, type Schemas } from "@/api/queries";
import { ShapeIcon } from "@/components/board/shapes";
import { Button } from "@/components/ui/button";
import { FormError, Input } from "@/components/ui/field";
import { say, sayProblem } from "@/components/ui/messages";
import { Stepper } from "@/components/ui/stepper";
import { insideText } from "@/lib/kits";
import { rupees } from "@/lib/money";

type Offer = Schemas["CounterOffer"];
/** The tags are only there for items that someone scanned. Any other item is as good. */
export type Wanted = { product: string; name: string; quantity: number; tags: string[] };

const FIRST = 8;

type Props = {
  from: string;
  until: string;
  wanted: Wanted[];
  /** Scanners are quicker than the server, so each change starts from the newest list. */
  onChange: (change: (wanted: Wanted[]) => Wanted[]) => void;
};

/** What they take along. Typing a few letters is enough, and scanning a label works too. */
export function What({ from, until, wanted, onChange }: Props) {
  const cache = useQueryClient();
  const [words, setWords] = useState("");
  const [isLong, setIsLong] = useState(false);
  const q = useDeferredValue(words.trim());
  const days = { first_day: from, last_day: until };
  const found = useQuery(queries.offers({ ...days, ...(q ? { q } : {}) }));
  const offers = found.data ?? [];
  const shown = isLong || q ? offers : offers.slice(0, FIRST);

  const quantityOf = (slug: string) =>
    wanted.find(({ product }) => product === slug)?.quantity ?? 0;
  const put = (offer: Offer, quantity: number) =>
    onChange((before) => changed(before, offer, quantity));

  const addFirst = async (event: KeyboardEvent) => {
    if (event.key !== "Enter") {
      return;
    }
    // A scanner types the tag and presses Enter. That mustn't send the whole form.
    event.preventDefault();
    const typed = words.trim();
    if (!typed) {
      return;
    }
    // The next one can be scanned right away, while this one is still being looked up.
    setWords("");
    try {
      const [first] = await cache.fetchQuery(queries.offers({ ...days, q: typed }));
      if (!first) {
        say(`Nothing matches "${typed}".`);
      } else if (!first.free) {
        say(`${first.name} isn't free on these days.`);
      } else {
        onChange((before) => oneMore(before, first));
      }
    } catch (error) {
      sayProblem(error);
    }
  };

  return (
    <div>
      <Input
        type="search"
        aria-label="Find a product"
        placeholder="Type a name, or scan a label"
        autoComplete="off"
        value={words}
        onChange={(event) => setWords(event.target.value)}
        onKeyDown={addFirst}
        className="mb-3"
      />
      <FormError>{found.isError && found.error.message}</FormError>
      {found.isSuccess && offers.length === 0 && (
        <p className="border-t border-rule py-6 text-soft">
          {q
            ? `Nothing matches "${q}".`
            : "There's nothing to rent out yet. Add products on the Shop page, and say which items they are."}
        </p>
      )}
      <ul className="border-b border-rule">
        {shown.map((offer) => {
          const quantity = quantityOf(offer.slug);
          return (
            <li key={offer.slug} className="flex items-center gap-3 border-t border-rule py-2.5">
              <Thumbnail shape={offer.shape} photo={offer.photos[0]} />
              <span className="min-w-0 grow">
                <strong className="block font-semibold">{offer.name}</strong>
                {offer.contents.length > 0 && (
                  <span className="block text-soft">{insideText(offer.contents)}</span>
                )}
                <span className="text-soft">{freeText(offer)}</span>
              </span>
              <span className="figures shrink-0 text-right">{rupees(offer.rent ?? 0)}</span>
              <span className="flex w-28 shrink-0 justify-end">
                {quantity > 0 ? (
                  <Stepper
                    label={`How many of ${offer.name}`}
                    value={quantity}
                    most={offer.free}
                    onChange={(next) => put(offer, next)}
                  />
                ) : (
                  <Button disabled={!offer.free} onClick={() => put(offer, 1)}>
                    {offer.free ? "Add" : "Taken"}
                    <span className="sr-only"> {offer.name}</span>
                  </Button>
                )}
              </span>
            </li>
          );
        })}
      </ul>
      {shown.length < offers.length && (
        <Button look="quiet" onClick={() => setIsLong(true)} className="mt-2">
          Show all {offers.length}
        </Button>
      )}
    </div>
  );
}

function Thumbnail({
  shape,
  photo,
}: {
  shape: Offer["shape"];
  photo: Offer["photos"][0] | undefined;
}) {
  return photo ? (
    // biome-ignore lint/performance/noImgElement: a worker made it the right size.
    <img
      src={photo.small_url}
      alt=""
      loading="lazy"
      className="size-10 shrink-0 rounded-sm bg-white object-contain"
    />
  ) : (
    <span className="grid size-10 shrink-0 place-items-center rounded-sm bg-wall">
      <ShapeIcon shape={shape} className="size-7 text-enamel" />
    </span>
  );
}

/** Scanning the same item twice doesn't make it two. */
export function oneMore(wanted: Wanted[], offer: Offer): Wanted[] {
  const line = wanted.find(({ product }) => product === offer.slug);
  const isInHand = offer.scanned !== null && line?.tags.includes(offer.scanned);
  return isInHand ? wanted : changed(wanted, offer, (line?.quantity ?? 0) + 1);
}

/** The list with so many of this one, but never more than there are. */
function changed(wanted: Wanted[], offer: Offer, quantity: number): Wanted[] {
  const line = wanted.find(({ product }) => product === offer.slug);
  const most = Math.min(quantity, offer.free ?? quantity);
  if (most <= 0) {
    return wanted.filter(({ product }) => product !== offer.slug);
  }
  const tags = [...(line?.tags ?? []), ...(offer.scanned ? [offer.scanned] : [])];
  const next = {
    product: offer.slug,
    name: offer.name,
    quantity: most,
    tags: [...new Set(tags)].slice(0, most),
  };
  return line ? wanted.map((one) => (one === line ? next : one)) : [...wanted, next];
}

const freeText = ({ free, total }: Offer) =>
  free === 0 ? "None free on these days" : `${free} of ${total} free`;
