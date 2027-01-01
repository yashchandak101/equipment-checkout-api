import type { Schemas } from "@/api/queries";
import { ShapeIcon } from "@/components/board/shapes";
import { cx } from "@/lib/cx";

const MOST = 6;
const LOW = "min-h-32";

type Wall = {
  size?: string;
  /** Next to cards with a photo, the wall is as high as theirs. */
  height?: string;
};
type KitProps = Wall & { contents: Schemas["KitContent"][]; isFree: boolean };
type Props = Wall & {
  shape: Schemas["Shape"];
  total: number;
  /** Null when nobody chose days yet. Then everything hangs in its place. */
  free: number | null;
};

/** Everything that's in a kit hangs next to each other. Without one that's free, it's shadows. */
export function KitPegs({ contents, isFree, size = "size-11", height = LOW }: KitProps) {
  const shapes = contents.flatMap(({ name, shape, quantity }) =>
    Array.from({ length: quantity }, (_, index) => ({ key: `${name} ${index}`, shape })),
  );
  return (
    <div
      className={cx("pegboard flex flex-wrap items-center justify-center gap-3 px-4 py-3", height)}
      aria-hidden
    >
      {shapes.slice(0, MOST).map(({ key, shape }) => (
        <ShapeIcon
          key={key}
          shape={shape}
          className={cx(size, isFree ? "text-enamel" : "text-shadow")}
        />
      ))}
      {shapes.length > MOST && <span className="tag-text text-lg">+{shapes.length - MOST}</span>}
    </div>
  );
}

/** What's free hangs on the wall. What someone else has on those days leaves its shadow. */
export function StockPegs({ shape, total, free, size = "size-14", height = LOW }: Props) {
  const shown = Math.min(total, MOST);
  const hanging = free === null ? shown : Math.min(free, shown);
  return (
    <div className={cx("pegboard flex items-center justify-center gap-3 px-4", height)} aria-hidden>
      {Array.from({ length: Math.max(shown, 1) }, (_, index) => (
        <ShapeIcon
          // biome-ignore lint/suspicious/noArrayIndexKey: these are identical, and never move.
          key={index}
          shape={shape}
          className={cx(size, index < hanging ? "text-enamel" : "text-shadow")}
        />
      ))}
      {total > MOST && <span className="tag-text text-lg">+{total - MOST}</span>}
    </div>
  );
}
