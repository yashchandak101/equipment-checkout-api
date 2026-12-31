"use client";

import { Tooltip } from "@base-ui/react/tooltip";
import Link from "next/link";
import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import type { Schemas } from "@/api/queries";
import { initials } from "@/components/shell/nav";
import { cx } from "@/lib/cx";
import { dateTime, dueText } from "@/lib/time";
import { type Shape, ShapeIcon } from "./shapes";

export type Item = Schemas["BoardItem"];
export type PegState = "here" | "out" | "mine" | "late" | "repair";

export function stateOf(item: Item, now: number): PegState {
  if (item.status === "AVAILABLE") {
    return "here";
  }
  if (item.status === "MAINTENANCE") {
    return "repair";
  }
  if (item.due_at && Date.parse(item.due_at) < now) {
    return "late";
  }
  return item.is_mine ? "mine" : "out";
}

export function tagText(item: Item, state: PegState): string {
  if (state === "repair") {
    return "Fix";
  }
  if (item.is_mine) {
    return "You";
  }
  if (item.is_rented) {
    return "Rent";
  }
  return item.holder ? initials(item.holder) : "Out";
}

function sizeOf(count: number): { size: string; isSmall: boolean } {
  if (count <= 150) {
    return { size: "3.25rem", isSmall: false };
  }
  return count <= 600 ? { size: "2rem", isSmall: true } : { size: "1.25rem", isSmall: true };
}

type Props = {
  board: Schemas["Board"];
  now: number;
  timeZone: string;
};

/**
 * The equipment room as a tool wall. What's here hangs in its place. What isn't leaves its
 * painted shadow behind, with a tag that says who has it.
 */
export function Board({ board, now, timeZone }: Props) {
  const [handle] = useState(() => Tooltip.createHandle<Item>());
  const wall = useRef<HTMLDivElement>(null);
  const { size, isSmall } = sizeOf(board.items.length);
  const groups = board.categories
    .map((category) => ({
      ...category,
      items: board.items.filter((item) => item.category === category.slug),
    }))
    .filter(({ items }) => items.length > 0);

  return (
    <Tooltip.Provider delay={120}>
      <Wall wallRef={wall} size={size}>
        {groups.map(({ slug, name, shape, items }) => {
          const here = items.filter((item) => item.status === "AVAILABLE").length;
          return (
            <section key={slug} aria-label={name}>
              <h2 className="mb-1 flex items-baseline justify-between gap-3 border-b border-enamel/25 pb-1 text-xs">
                <span className="font-semibold">{name}</span>
                <span className="figures text-enamel/80">
                  {here} of {items.length} here
                </span>
              </h2>
              <ul className="flex flex-wrap">
                {items.map((item) => (
                  <li key={item.id}>
                    <Tooltip.Trigger
                      handle={handle}
                      payload={item}
                      render={
                        <Link
                          href={`/equipment/${item.id}`}
                          prefetch={false}
                          data-peg
                          // One stop for the Tab key. The arrow keys do the rest, see Wall.
                          tabIndex={item === groups[0]?.items[0] ? 0 : -1}
                          aria-label={`${item.asset_tag}, ${item.name}: ${stateText(item, now)}`}
                        />
                      }
                    >
                      <Peg shape={shape} state={stateOf(item, now)} isSmall={isSmall}>
                        {tagText(item, stateOf(item, now))}
                      </Peg>
                    </Tooltip.Trigger>
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
      </Wall>
      <Tooltip.Root handle={handle}>
        {({ payload: item }) => (
          <Tooltip.Portal>
            <Tooltip.Positioner sideOffset={2} className="z-40">
              <Tooltip.Popup className="max-w-64 rounded-md bg-paper px-3 py-2 text-ink shadow-[0_6px_24px_-6px_rgb(9_38_35/70%)]">
                {item && (
                  <>
                    <p className="font-semibold">{item.name}</p>
                    <p className="tag-text text-xs text-soft">{item.asset_tag}</p>
                    <p className={cx("mt-1", stateOf(item, now) === "late" && "text-late-ink")}>
                      {stateText(item, now)}
                    </p>
                    {item.due_at && (
                      <p className="text-xs text-soft">{dateTime(item.due_at, timeZone, now)}</p>
                    )}
                  </>
                )}
              </Tooltip.Popup>
            </Tooltip.Positioner>
          </Tooltip.Portal>
        )}
      </Tooltip.Root>
    </Tooltip.Provider>
  );
}

export function stateText(item: Item, now: number): string {
  if (item.status === "AVAILABLE") {
    return "Here";
  }
  if (item.status === "MAINTENANCE") {
    return "Being repaired";
  }
  const who = item.is_mine ? "You have it" : item.holder ? `${item.holder} has it` : "Out";
  return item.due_at ? `${who}, ${dueText(item.due_at, now)}` : who;
}

type WallProps = {
  children: ReactNode;
  size: string;
  wallRef?: React.RefObject<HTMLDivElement | null>;
};

export function Wall({ children, size, wallRef }: WallProps) {
  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: it only moves the focus between links.
    <div
      ref={wallRef}
      onKeyDown={moveWithArrows}
      style={{ "--peg": size } as React.CSSProperties}
      className="pegboard grid gap-x-8 gap-y-5 rounded-sm p-4 sm:grid-cols-[repeat(auto-fit,minmax(21rem,1fr))] sm:p-6"
    >
      {children}
    </div>
  );
}

type PegProps = { shape: Shape; state: PegState; isSmall?: boolean; children?: ReactNode };

export function Peg({ shape, state, isSmall, children }: PegProps) {
  const isNew = useJustChanged(state);
  return (
    // Whatever contains this also says it in words.
    <span aria-hidden="true" className="peg" data-state={state}>
      <ShapeIcon shape={shape} />
      {state !== "here" &&
        (isSmall ? (
          <span className="peg-tag size-2.5 min-w-0 p-0" data-new={isNew || undefined} />
        ) : (
          <span className="peg-tag tag-text" data-new={isNew || undefined}>
            {children}
          </span>
        ))}
    </span>
  );
}

/** True after a change, but not on the first render, so only news moves on the screen. */
function useJustChanged(value: unknown): boolean {
  const first = useRef(value);
  const [hasChanged, setHasChanged] = useState(false);
  useEffect(() => {
    if (first.current !== value) {
      setHasChanged(true);
    }
  }, [value]);
  return hasChanged;
}

/** Left and right go along the items. Up and down go to the closest one in the next row. */
function moveWithArrows(event: KeyboardEvent<HTMLElement>): void {
  const pegs = [...event.currentTarget.querySelectorAll<HTMLElement>("[data-peg]")];
  const current = pegs.indexOf(event.target as HTMLElement);
  if (current === -1) {
    return;
  }
  const next = nextPeg(pegs, current, event.key);
  if (!next) {
    return;
  }
  event.preventDefault();
  pegs[current]?.setAttribute("tabindex", "-1");
  next.setAttribute("tabindex", "0");
  next.focus();
}

function nextPeg(pegs: HTMLElement[], current: number, key: string): HTMLElement | undefined {
  switch (key) {
    case "ArrowRight":
      return pegs[current + 1];
    case "ArrowLeft":
      return pegs[current - 1];
    case "Home":
      return pegs[0];
    case "End":
      return pegs.at(-1);
    case "ArrowUp":
    case "ArrowDown": {
      const from = pegs[current]?.getBoundingClientRect();
      if (!from) {
        return undefined;
      }
      const direction = key === "ArrowDown" ? 1 : -1;
      const distance = (peg: HTMLElement) => {
        const to = peg.getBoundingClientRect();
        const down = (to.top - from.top) * direction;
        // The next row matters most, then how far it is to the side.
        return down < 4 ? Number.POSITIVE_INFINITY : down * 100 + Math.abs(to.left - from.left);
      };
      const closest = pegs.reduce((best, peg) => (distance(peg) < distance(best) ? peg : best));
      return Number.isFinite(distance(closest)) ? closest : undefined;
    }
    default:
      return undefined;
  }
}

const LEGEND: { state: PegState; text: string; tag?: string }[] = [
  { state: "here", text: "Here" },
  { state: "out", text: "Out", tag: "AM" },
  { state: "mine", text: "With you", tag: "You" },
  { state: "late", text: "Late", tag: "AM" },
  { state: "repair", text: "Being repaired", tag: "Fix" },
];

export function Legend() {
  return (
    <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5 text-xs text-soft" aria-hidden="true">
      {LEGEND.map(({ state, text, tag }) => (
        <li key={state} className="flex items-center gap-2">
          <span
            className="pegboard inline-grid rounded-tag"
            style={{ "--peg": "2.25rem" } as React.CSSProperties}
          >
            <Peg shape="camera" state={state}>
              {tag}
            </Peg>
          </span>
          {text}
        </li>
      ))}
    </ul>
  );
}
