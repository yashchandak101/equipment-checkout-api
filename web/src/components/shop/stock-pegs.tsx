import type { Schemas } from "@/api/queries";
import { ShapeIcon } from "@/components/board/shapes";
import { cx } from "@/lib/cx";

const MOST = 6;

type KitProps = { contents: Schemas["KitContent"][]; isFree: boolean; size?: string };
type Props = {
  shape: Schemas["Shape"];
  total: number;
  /** Null when nobody chose days yet. Then everything hangs in its place. */
  free: number | null;
  size?: string;
};

/** Everything that's in a kit hangs next to each other. Without one that's free, it's shadows. */
export function KitPegs({ contents, isFree, size = "size-11" }: KitProps) {
  const shapes = contents.flatMap(({ name, shape, quantity }) =>
    Array.from({ length: quantity }, (_, index) => ({ key: `${name} ${index}`, shape })),
  );
  return (
    <div
      className="pegboard flex min-h-32 flex-wrap items-center justify-center gap-3 px-4 py-3"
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
export function StockPegs({ shape, total, free, size = "size-14" }: Props) {
  const shown = Math.min(total, MOST);
  const hanging = free === null ? shown : Math.min(free, shown);
  return (
    <div className="pegboard flex min-h-32 items-center justify-center gap-3 px-4" aria-hidden>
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
