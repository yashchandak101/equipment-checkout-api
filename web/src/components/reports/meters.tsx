import type { ReactNode } from "react";
import { percent } from "@/lib/chart";

export type Meter = { key: string | number; name: ReactNode; share: number; details?: string };

/** For how much of the time something was out, from never to always. */
export function Meters({ rows }: { rows: Meter[] }) {
  return (
    <ul className="flex flex-col gap-3">
      {rows.map(({ key, name, share, details }) => (
        <li
          key={key}
          className="grid grid-cols-[minmax(0,1fr)_3rem] items-center gap-x-3 gap-y-1 sm:grid-cols-[11rem_minmax(0,1fr)_3rem]"
        >
          <span className="min-w-0">
            <span className="block truncate">{name}</span>
            {details && <span className="block truncate text-xs text-soft">{details}</span>}
          </span>
          <span
            aria-hidden="true"
            className="col-span-2 row-start-2 h-2.5 rounded-r-[4px] bg-enamel sm:col-span-1 sm:col-start-2 sm:row-start-1"
          >
            <span
              className="block h-full rounded-r-[4px] bg-wall"
              style={{ width: `${share * 100}%`, minWidth: share > 0 ? 2 : 0 }}
            />
          </span>
          <span className="figures text-right font-semibold sm:col-start-3">{percent(share)}</span>
        </li>
      ))}
    </ul>
  );
}
