import type { Schemas } from "@/api/queries";
import { Sideways } from "@/components/ui/sideways";
import { cx } from "@/lib/cx";

type Photo = Schemas["ShopPhoto"];
type Props = { photos: Photo[]; name: string; isFree: boolean };

const print = (isFree: boolean) =>
  cx(
    "max-w-full rounded-sm bg-white object-contain p-1.5 transition-opacity",
    !isFree && "opacity-35 grayscale",
  );

/** Hangs on the wall like a print. If someone else has the thing, the print fades. */
export function PhotoCard({ photos, name, isFree }: Props) {
  const [first] = photos;
  return first ? (
    <div className="pegboard flex h-44 items-center justify-center p-3">
      {/* biome-ignore lint/performance/noImgElement: a worker made it the right size. */}
      <img
        src={first.medium_url}
        alt={name}
        width={first.width ?? undefined}
        height={first.height ?? undefined}
        loading="lazy"
        className={cx("h-full w-auto", print(isFree))}
      />
    </div>
  ) : null;
}

/** All of them in a row. On a phone, people push them to the side. */
export function PhotoRow({ photos, name, isFree }: Props) {
  return (
    <Sideways label={`Photos of ${name}`} className="-mx-4 snap-x px-4 pb-2 sm:-mx-8 sm:px-8">
      <ul className="flex w-max gap-4">
        {photos.map((photo, index) => (
          <li key={photo.id} className="shrink-0 snap-center">
            {/* biome-ignore lint/performance/noImgElement: as above. */}
            <img
              src={photo.large_url}
              alt={photos.length > 1 ? `${name}, photo ${index + 1}` : name}
              width={photo.width ?? undefined}
              height={photo.height ?? undefined}
              loading={index === 0 ? "eager" : "lazy"}
              className={cx("h-64 w-auto max-w-[85vw] sm:h-88", print(isFree))}
            />
          </li>
        ))}
      </ul>
    </Sideways>
  );
}
