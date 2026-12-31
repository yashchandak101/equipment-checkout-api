"use client";

import { type KeyboardEvent, useRef, useState } from "react";
import { longMonth, roundUp, shortMonth } from "@/lib/chart";
import { cx } from "@/lib/cx";

export type MonthValue = {
  /** Its first day, such as "2026-12-01". */
  month: string;
  value: number;
  /** What to say about it when someone points at it. */
  text: string;
};

type Props = {
  title: string;
  /** The one thing to take away, in words. */
  about: string;
  months: MonthValue[];
  look: "columns" | "line";
  axis: (value: number) => string;
};

/**
 * One number for every month. It's drawn with percentages, so it arrives finished from the
 * server and fits any width. Every month is a button: pointing at it, or walking there with the
 * arrow keys, says exactly what it was.
 */
export function MonthChart({ title, about, months, look, axis }: Props) {
  const [active, setActive] = useState<number | null>(null);
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const top = roundUp(Math.max(...months.map(({ value }) => value)));
  const height = (value: number) => (value / top) * 100;
  const middle = (index: number) => ((index + 0.5) / months.length) * 100;
  const last = months.length - 1;
  const shown = active === null ? undefined : months[active];

  function walk(event: KeyboardEvent, from: number) {
    const to = { ArrowLeft: from - 1, ArrowRight: from + 1, Home: 0, End: last }[event.key];
    if (to !== undefined && to >= 0 && to <= last) {
      event.preventDefault();
      buttons.current[to]?.focus();
    }
  }

  return (
    <figure className="min-w-0">
      <figcaption>
        <span className="title block text-lg">{title}</span>
        <span className="block min-h-[2.8em] text-xs text-soft">{about}</span>
      </figcaption>
      <div className="relative mt-3 ml-11 h-40">
        {[1, 0.5, 0].map((part) => (
          <div
            key={part}
            aria-hidden="true"
            className="absolute inset-x-0 border-t border-rule"
            style={{ bottom: `${part * 100}%` }}
          >
            <span className="figures absolute right-full -translate-y-1/2 pr-2 text-[0.6875rem] text-soft">
              {axis(top * part)}
            </span>
          </div>
        ))}
        {look === "line" && (
          <svg
            aria-hidden="true"
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
            className="absolute inset-0 size-full overflow-visible"
          >
            <polyline
              points={months
                .map(({ value }, index) => `${middle(index)},${100 - height(value)}`)
                .join(" ")}
              className="fill-none stroke-late-ink"
              strokeWidth="2"
              strokeLinejoin="round"
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
        )}
        <div className="absolute inset-0 flex">
          {months.map(({ month, value, text }, index) => (
            <button
              key={month}
              type="button"
              ref={(button) => {
                buttons.current[index] = button;
              }}
              // One stop for the Tab key, and the arrows for the rest.
              tabIndex={index === (active ?? last) ? 0 : -1}
              aria-label={`${longMonth(month)}: ${text}`}
              onPointerEnter={() => setActive(index)}
              onPointerLeave={() => setActive(null)}
              onFocus={() => setActive(index)}
              onBlur={() => setActive(null)}
              onKeyDown={(event) => walk(event, index)}
              className="relative flex h-full flex-1 cursor-default items-end justify-center"
            >
              {look === "columns" ? (
                <span
                  className={cx(
                    "w-[62%] max-w-6 rounded-t-[4px] transition-colors",
                    active === null || active === index ? "bg-wall" : "bg-wall/45",
                  )}
                  style={{ height: `${height(value)}%`, minHeight: value > 0 ? 2 : 0 }}
                />
              ) : (
                <span
                  className={cx(
                    "absolute left-1/2 size-2 -translate-x-1/2 translate-y-1/2 rounded-full bg-late-ink ring-2 ring-bench transition-transform",
                    active === index && "scale-150",
                    index !== last && active !== index && "opacity-0",
                  )}
                  style={{ bottom: `${height(value)}%` }}
                />
              )}
            </button>
          ))}
        </div>
        {shown && active !== null && (
          <div
            aria-hidden="true"
            className={cx(
              "pointer-events-none absolute z-10 mb-2.5 w-max max-w-44 rounded-md bg-ink px-2.5 py-1.5 text-xs text-white",
              // At the edges it would stick out of the page.
              active < months.length / 3
                ? "-translate-x-3"
                : active >= (months.length * 2) / 3
                  ? "-translate-x-[calc(100%-0.75rem)]"
                  : "-translate-x-1/2",
            )}
            style={{ left: `${middle(active)}%`, bottom: `${height(shown.value)}%` }}
          >
            <span className="block font-semibold">{longMonth(shown.month)}</span>
            {shown.text}
          </div>
        )}
      </div>
      <div aria-hidden="true" className="ml-11 flex border-t border-soft/60 pt-1">
        {months.map(({ month }, index) => (
          <span
            key={month}
            className="tag-text flex-1 text-center text-[0.6875rem] font-normal text-soft"
          >
            {shortMonth(month)}
            {(index === 0 || month.slice(5, 7) === "01") && (
              <span className="block">{month.slice(0, 4)}</span>
            )}
          </span>
        ))}
      </div>
    </figure>
  );
}
