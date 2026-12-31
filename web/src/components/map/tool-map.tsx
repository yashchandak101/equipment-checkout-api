"use client";

import { type ReactNode, type RefObject, useMemo } from "react";
import type { Schemas } from "@/api/queries";
import { ShapeIcon } from "@/components/board/shapes";
import { cx } from "@/lib/cx";
import {
  distanceText,
  group,
  holes,
  metersPerPixel,
  type Place,
  type Size,
  tilesFor,
  toScreen,
  type View,
} from "@/lib/map";

export type Pin = Schemas["Pin"];
export type Zone = Schemas["Zone"];

type Props = {
  box: RefObject<HTMLDivElement | null>;
  size: Size;
  view: View | null;
  /** Someone is moving the map right now, so nothing may lag behind. */
  isMoving: boolean;
  streets: Streets | null;
  zones: Zone[];
  /** How many tracked items are at each place, by its id. */
  countAt: Map<number, number>;
  pins: Pin[];
  selected: Pin | undefined;
  onSelect: (pin: Pin | null) => void;
  onZoomTo: (pins: Pin[]) => void;
  trail: Place[] | undefined;
  /** Where the selected item was at some earlier time. */
  ghost: Place | undefined;
  children?: ReactNode;
};
export type Streets = { url: string; credit: string };

const CLOSEST = 40;

/**
 * The tool wall, continued outside. The holes in it are the scale, and what's away hangs where it
 * is. What's at home is only counted: it hangs on the board.
 */
export function ToolMap({ box, size, view, isMoving, streets, children, ...rest }: Props) {
  const wall = view && holes(view);
  const origin = view && toScreen({ lat: 0, lon: 0 }, view, size);
  return (
    // biome-ignore lint/a11y/useSemanticElements: a fieldset is for forms.
    <div
      ref={box}
      role="group"
      aria-label="Map. Move it with the arrow keys, and zoom with plus and minus."
      // biome-ignore lint/a11y/noNoninteractiveTabindex: the arrow keys need the focus.
      tabIndex={0}
      className={cx(
        "relative h-[58vh] min-h-88 cursor-grab touch-none overflow-hidden rounded-sm select-none active:cursor-grabbing lg:h-[calc(100dvh-15rem)]",
        streets ? "bg-enamel [--mark:var(--color-wall)]" : "pegboard [--mark:var(--color-enamel)]",
      )}
      style={
        wall && origin && !streets
          ? ({
              "--hole": `${wall.pixels}px`,
              // The holes belong to the ground, so they move with it.
              backgroundPosition: `${origin.x % wall.pixels}px ${origin.y % wall.pixels}px`,
            } as React.CSSProperties)
          : undefined
      }
    >
      {view && size.width > 0 && (
        <>
          {streets && <Tiles streets={streets} view={view} size={size} />}
          <OnTheGround {...rest} view={view} size={size} />
          <Pins {...rest} view={view} size={size} isMoving={isMoving} />
          <p className="pointer-events-none absolute right-2 bottom-2 z-20 rounded-tag bg-wall/85 px-1.5 text-xs text-enamel">
            {streets ? streets.credit : `The holes are ${distanceText(wall?.meters ?? 0)} apart`}
          </p>
        </>
      )}
      {children}
    </div>
  );
}

type Layer = Omit<Props, "box" | "children" | "streets" | "view" | "isMoving"> & { view: View };

/** Everything that's painted on the ground: the zones, and the way that something took. */
function OnTheGround({ zones, countAt, trail, ghost, view, size }: Layer) {
  const scale = metersPerPixel(view);
  const line = useMemo(
    () =>
      trail
        ?.map((place) => toScreen(place, view, size))
        .map(({ x, y }) => `${x.toFixed(1)},${y.toFixed(1)}`)
        .join(" "),
    [trail, view, size],
  );
  const past = ghost && toScreen(ghost, view, size);
  return (
    <>
      <svg aria-hidden="true" className="pointer-events-none absolute inset-0 size-full">
        {zones.map(({ id, kind, radius, ...place }) => {
          const { x, y } = toScreen(place, view, size);
          return (
            <circle
              key={id}
              cx={x}
              cy={y}
              r={Math.max(radius / scale, kind === "home" ? 9 : 0)}
              className={
                kind === "home"
                  ? "fill-(--mark)/20 stroke-(--mark) stroke-2"
                  : "fill-none stroke-(--mark)/60 stroke-[1.5] [stroke-dasharray:7_7]"
              }
            />
          );
        })}
        {line && (
          <>
            <polyline
              points={line}
              className="fill-none stroke-shadow stroke-7 [stroke-linejoin:round]"
            />
            <polyline
              points={line}
              className="fill-none stroke-tape stroke-[3.5] [stroke-linejoin:round]"
            />
          </>
        )}
        {past && (
          <circle cx={past.x} cy={past.y} r={7} className="fill-paper stroke-ink stroke-[2.5]" />
        )}
      </svg>
      {zones
        .filter(({ kind }) => kind === "home")
        .map((zone) => {
          const { x, y } = toScreen(zone, view, size);
          const count = countAt.get(zone.id) ?? 0;
          return (
            <p
              key={zone.id}
              className="tag-text pointer-events-none absolute top-0 left-0 rounded-tag bg-enamel px-1.5 py-px text-xs whitespace-nowrap text-ink"
              style={{
                translate: `calc(${x}px - 50%) ${y + Math.max(zone.radius / scale, 9) + 5}px`,
              }}
            >
              {zone.name}
              {count > 0 && `, ${count} here`}
            </p>
          );
        })}
    </>
  );
}

function Pins({ pins, selected, onSelect, onZoomTo, view, size, isMoving }: Layer & Moving) {
  const at = (pin: Pin) => toScreen(pin, view, size);
  // The selected one comes first, so it stands for its group and is never hidden in it.
  const inOrder = [...pins].sort((a, b) => rank(b, selected) - rank(a, selected));
  return (
    <ul>
      {group(inOrder, at, CLOSEST).map((together) => {
        const [first] = together;
        if (!first) {
          return null;
        }
        const { x, y } = at(first);
        const isSelected = first.tracker_id === selected?.tracker_id;
        const isAlone = together.length === 1 || isSelected;
        return (
          <li
            key={first.tracker_id}
            className={cx(
              "absolute top-0 left-0",
              isSelected && "z-10",
              !isMoving && "motion-safe:transition-[translate] motion-safe:duration-1000",
            )}
            style={{ translate: `calc(${x}px - 50%) calc(${y}px - 50%)` }}
          >
            <button
              type="button"
              aria-pressed={isAlone ? isSelected : undefined}
              aria-label={
                isAlone
                  ? `${first.asset_tag}, ${first.asset_name}`
                  : `${together.length} items close to each other: ${together.map((pin) => pin.asset_tag).join(", ")}`
              }
              onClick={() => (isAlone ? onSelect(isSelected ? null : first) : onZoomTo(together))}
              className="grid cursor-pointer place-items-center rounded-tag drop-shadow-[0_1px_0_rgb(6_30_28/60%)]"
            >
              {isAlone && <ShapeIcon shape={first.shape} className="size-9 text-(--mark)" />}
              <span
                className={cx(
                  "tag-text -mt-1.5 rounded-tag px-1.5 py-px text-xs text-ink",
                  together.some((pin) => pin.alerts.length > 0)
                    ? "bg-late"
                    : isSelected
                      ? "bg-tape"
                      : "bg-[#f7faf8]",
                )}
              >
                {isAlone ? first.asset_tag : `${together.length} items`}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

type Moving = { isMoving: boolean };

const rank = (pin: Pin, selected: Pin | undefined) =>
  (pin.tracker_id === selected?.tracker_id ? 2 : 0) + (pin.alerts.length > 0 ? 1 : 0);

/** Pictures of streets, for companies that have set up a server for them. */
function Tiles({ streets, view, size }: { streets: Streets; view: View; size: Size }) {
  return tilesFor(view, size).map(({ id, x, y, z, left, top, width }) => (
    // biome-ignore lint/performance/noImgElement: these are small pictures from another server.
    <img
      key={id}
      src={streets.url.replace("{z}", `${z}`).replace("{x}", `${x}`).replace("{y}", `${y}`)}
      alt=""
      draggable={false}
      className="absolute top-0 left-0 max-w-none"
      style={{ translate: `${left}px ${top}px`, width, height: width }}
    />
  ));
}

/** The middle of the map, for whoever is choosing a place. */
export function Crosshair({ radius, view }: { radius: number; view: View }) {
  const pixels = radius / metersPerPixel(view);
  return (
    <svg aria-hidden="true" className="pointer-events-none absolute inset-0 size-full">
      <circle cx="50%" cy="50%" r={pixels} className="fill-tape/25 stroke-tape stroke-2" />
      <circle cx="50%" cy="50%" r={3} className="fill-tape" />
    </svg>
  );
}
