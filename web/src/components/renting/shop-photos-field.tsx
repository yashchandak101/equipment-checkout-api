"use client";

import type { Schemas } from "@/api/queries";
import { useFileAddress } from "@/components/actions/photo-field";
import { Cross } from "@/components/ui/icons";
import { MOST_PHOTOS } from "@/lib/photos";

/** One that customers see already, or one that's still on this computer. */
export type Picture = Schemas["ShopPhoto"] | File;
type Props = { pictures: Picture[]; onChange: (pictures: Picture[]) => void };

const keyOf = (picture: Picture) =>
  picture instanceof File ? `${picture.name} ${picture.lastModified}` : picture.id;

export function ShopPhotosField({ pictures, onChange }: Props) {
  const without = (picture: Picture) => pictures.filter((other) => other !== picture);
  return (
    <div>
      <p className="font-semibold">Photos</p>
      <ul className="mt-2 flex flex-wrap gap-2 empty:hidden">
        {pictures.map((picture, index) => (
          <li key={keyOf(picture)} className="relative">
            <button
              type="button"
              disabled={index === 0}
              onClick={() => onChange([picture, ...without(picture)])}
              aria-label={index === 0 ? "Photo 1, the first one" : `Put photo ${index + 1} first`}
              className="block enabled:cursor-pointer"
            >
              <Thumbnail picture={picture} isFirst={index === 0} />
            </button>
            <button
              type="button"
              onClick={() => onChange(without(picture))}
              aria-label={`Remove photo ${index + 1}`}
              className="absolute -top-1.5 -right-1.5 grid size-6 cursor-pointer place-items-center rounded-full bg-ink text-white [&_svg]:size-3.5"
            >
              <Cross />
            </button>
          </li>
        ))}
        {pictures.length < MOST_PHOTOS && (
          <li>
            <label className="grid size-20 cursor-pointer place-items-center rounded-md text-center text-xs font-semibold ring-1 ring-[#8fa49d] ring-inset focus-within:outline-2 focus-within:outline-offset-2 hover:bg-bench">
              Add
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                multiple
                aria-label="Add photos"
                className="sr-only"
                onChange={(event) => {
                  onChange([...pictures, ...(event.target.files ?? [])].slice(0, MOST_PHOTOS));
                  event.target.value = "";
                }}
              />
            </label>
          </li>
        )}
      </ul>
      <p className="mt-1.5 text-xs text-soft">
        {pictures.length > 1
          ? "Customers see the first one in the list. Press another one to put it first."
          : "Without one, customers see a drawing."}
      </p>
    </div>
  );
}

function Thumbnail({ picture, isFirst }: { picture: Picture; isFirst: boolean }) {
  const file = picture instanceof File ? picture : null;
  const local = useFileAddress(file);
  const address = picture instanceof File ? local : picture.status === "READY" && picture.small_url;
  const frame = `size-20 rounded-md ${isFirst ? "ring-2 ring-ink" : "ring-1 ring-rule"}`;
  return address ? (
    // biome-ignore lint/performance/noImgElement: it's small already, or still on this computer.
    <img src={address} alt="" className={`${frame} bg-white object-contain`} />
  ) : (
    <span
      className={`${frame} grid place-items-center bg-enamel p-1.5 text-center text-xs text-soft`}
    >
      {picture instanceof File || picture.status === "WAITING" ? "Getting ready" : "Not a photo"}
    </span>
  );
}
