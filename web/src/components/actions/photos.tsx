"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { useHere, useNow } from "@/components/shell/context";
import { Dialog } from "@/components/ui/dialog";
import { holderOf } from "@/lib/holders";
import { dateTime } from "@/lib/time";

type Shown = { photo: Schemas["Photo"]; checkOut: Schemas["CheckOut"] };

/** What the item looked like each time it changed hands, newest first. */
export function ItemPhotos({ tag }: { tag: string }) {
  const { timeZone } = useHere();
  const now = useNow();
  const [open, setOpen] = useState<Shown | null>(null);
  const { data } = useInfiniteQuery({
    ...queries.checkOuts({ asset_tag: tag }),
    select: rowsOf,
    // A worker makes the small copies, which takes a second or two.
    refetchInterval: ({ state }) =>
      state.data?.pages.some(({ results }) => results.some(isWaiting)) ? 2000 : false,
  });
  const shown = data?.flatMap((checkOut) => checkOut.photos.map((photo) => ({ photo, checkOut })));
  if (!shown?.length) {
    return null;
  }
  const caption = ({ photo, checkOut }: Shown) =>
    photo.moment === "TAKEN"
      ? `Taken by ${holderOf(checkOut)}, ${dateTime(checkOut.checked_out_at, timeZone, now)}`
      : `Returned by ${holderOf(checkOut)}, ${dateTime(checkOut.returned_at ?? now, timeZone, now)}`;

  return (
    <section>
      <h2 className="title mb-3 text-xl">Photos</h2>
      <ul className="flex flex-wrap gap-2">
        {shown.map((one) => (
          <li key={one.photo.id}>
            {one.photo.small_url ? (
              <button type="button" onClick={() => setOpen(one)} className="block cursor-pointer">
                {/* biome-ignore lint/performance/noImgElement: a worker made it the right size. */}
                <img
                  src={one.photo.small_url}
                  alt={caption(one)}
                  className="size-24 rounded-sm object-cover"
                />
              </button>
            ) : (
              <span className="grid size-24 place-items-center rounded-sm bg-enamel p-2 text-center text-xs text-soft">
                {one.photo.status === "BROKEN" ? "This file wasn't a photo" : "Getting ready"}
              </span>
            )}
          </li>
        ))}
      </ul>
      <Dialog
        open={open !== null}
        onOpenChange={() => setOpen(null)}
        title={open ? caption(open) : ""}
        description={open?.checkOut.condition_note}
      >
        {open?.photo.large_url && (
          // biome-ignore lint/performance/noImgElement: as above.
          <img src={open.photo.large_url} alt={caption(open)} className="w-full rounded-sm" />
        )}
      </Dialog>
    </section>
  );
}

const isWaiting = ({ photos }: Schemas["CheckOut"]) =>
  photos.some(({ status }) => status === "WAITING");
