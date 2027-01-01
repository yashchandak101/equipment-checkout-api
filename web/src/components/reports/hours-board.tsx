"use client";

import { useState } from "react";
import { Sideways } from "@/components/ui/sideways";
import { type BusyHour, hourName, openingHours, WEEKDAYS } from "@/lib/chart";
import { cx } from "@/lib/cx";

type Props = { hours: BusyHour[] };

/**
 * A week on the tool wall. Every hour is a hole, and the more things leave and come back in it,
 * the bigger the peg. It's a table, so a screen reader says the numbers.
 */
export function HoursBoard({ hours }: Props) {
  const [active, setActive] = useState<BusyHour | null>(null);
  const columns = openingHours(hours);
  const at = new Map(hours.map((row) => [`${row.weekday} ${row.hour}`, row]));
  const most = Math.max(1, ...hours.map(total));
  const busiest = hours.toSorted((a, b) => total(b) - total(a))[0];
  const shown = active ?? busiest;

  return (
    <figure>
      <figcaption>
        <h3 className="title text-lg">When it's busy</h3>
        <p className="text-xs text-soft" aria-live="polite">
          {shown ? (
            <>
              <span className="font-semibold text-ink">
                {WEEKDAYS[shown.weekday - 1]}, {hourName(shown.hour)} to{" "}
                {hourName((shown.hour + 1) % 24)}
              </span>
              {`: ${shown.taken} taken, ${shown.returned} brought back.`}
              {!active && " That's the busiest hour of the week."}
            </>
          ) : (
            "Nothing was taken or brought back."
          )}
        </p>
      </figcaption>
      <Sideways label="Hours of the week" className="mt-3 rounded-md bg-wall px-3 py-3">
        <table className="w-full border-collapse">
          <thead>
            <tr>
              <th>
                <span className="sr-only">Day</span>
              </th>
              {columns.map((hour, index) => (
                <th
                  key={hour}
                  scope="col"
                  className="tag-text min-w-6 pb-1 text-[0.6875rem] font-normal text-enamel/80"
                >
                  <span className="sr-only">{hourName(hour)}</span>
                  <span aria-hidden="true">{index % 2 === 0 && hour}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody onPointerLeave={() => setActive(null)}>
            {WEEKDAYS.map((name, day) => (
              <tr key={name}>
                <th
                  scope="row"
                  className="tag-text pr-2 text-left text-xs font-normal text-enamel/80"
                >
                  <span className="sr-only">{name}</span>
                  <span aria-hidden="true">{name.slice(0, 3)}</span>
                </th>
                {columns.map((hour) => {
                  const row = at.get(`${day + 1} ${hour}`);
                  const count = row ? total(row) : 0;
                  return (
                    <td
                      key={hour}
                      className="p-0"
                      onPointerEnter={() =>
                        setActive(row ?? { weekday: day + 1, hour, taken: 0, returned: 0 })
                      }
                    >
                      <span className="mx-auto grid size-6 place-items-center">
                        <span
                          aria-hidden="true"
                          className={cx(
                            "rounded-full",
                            count === 0 && "size-1 bg-wall-hole",
                            count > 0 && (row === busiest ? "bg-tape" : "bg-enamel"),
                            row && row === active && "ring-2 ring-tape",
                          )}
                          // The area says how much it is, not the width.
                          style={
                            count > 0
                              ? { width: size(count, most), height: size(count, most) }
                              : undefined
                          }
                        />
                        <span className="sr-only">{count}</span>
                      </span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </Sideways>
    </figure>
  );
}

const total = ({ taken, returned }: BusyHour) => taken + returned;
const size = (count: number, most: number) => Math.max(4, 22 * Math.sqrt(count / most));
