"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState } from "react";
import { queries, type Schemas } from "@/api/queries";
import { ShapeIcon } from "@/components/board/shapes";
import { useHere } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Cross } from "@/components/ui/icons";
import { cx } from "@/lib/cx";
import type { Place } from "@/lib/map";
import { dateTime } from "@/lib/time";
import { ALERT_TEXT, heardText, type Pin, speedText, whereText, type Zone } from "./where";

export const PERIODS = [
  { hours: 1, name: "1 hour" },
  { hours: 24, name: "1 day" },
  { hours: 168, name: "1 week" },
];

type Props = {
  pin: Pin;
  zones: Zone[];
  hours: number;
  onHours: (hours: number) => void;
  onGhost: (place: Place | undefined) => void;
  onShowAll: (places: Place[]) => void;
  onClose: () => void;
};

/** Everything about one item: where it is, who has it, and the way that it took. */
export function ItemCard({ pin, zones, hours, onHours, onGhost, onShowAll, onClose }: Props) {
  const { data: track, isError } = useQuery({
    ...queries.track(pin.tracker_id, hours),
    refetchInterval: 20_000,
  });
  return (
    <section
      aria-label={pin.asset_name}
      className="cursor-auto rounded-md bg-paper p-4 text-ink shadow-[0_6px_24px_-6px_rgb(9_38_35/70%)]"
    >
      <header className="flex items-start gap-3">
        <span className="pegboard grid size-11 shrink-0 place-items-center rounded-sm">
          <ShapeIcon shape={pin.shape} className="size-9" />
        </span>
        <div className="min-w-0 grow">
          <h2 className="truncate font-semibold">
            <Link
              href={`/equipment/${pin.asset_id}`}
              className="underline-offset-3 hover:underline"
            >
              {pin.asset_name}
            </Link>
          </h2>
          <p className="tag-text text-soft">{pin.asset_tag}</p>
        </div>
        <button
          type="button"
          aria-label="Close"
          onClick={onClose}
          className="-mt-1 -mr-2 grid size-8 shrink-0 cursor-pointer place-items-center rounded-md hover:bg-bench"
        >
          <Cross />
        </button>
      </header>
      {pin.alerts.map((alert) => (
        <p key={alert} className="mt-2 font-semibold text-late-ink">
          {ALERT_TEXT[alert]}
        </p>
      ))}
      <p className="mt-2">
        {pin.holder_name && `${pin.holder_name} has it. `}
        {[whereText(pin, zones), speedText(pin).toLowerCase()].filter(Boolean).join(", ")}.
      </p>
      <Heard pin={pin} />

      <fieldset aria-label="Which way to show" className="mt-3 flex items-center gap-1 text-xs">
        {PERIODS.map((period) => (
          <button
            key={period.hours}
            type="button"
            aria-pressed={period.hours === hours}
            onClick={() => onHours(period.hours)}
            className={cx(
              "cursor-pointer rounded-tag px-2 py-1",
              period.hours === hours ? "bg-tape font-semibold" : "text-soft hover:bg-enamel",
            )}
          >
            {period.name}
          </button>
        ))}
        <span className="figures ml-auto text-soft">{track && `${track.kilometers} km`}</span>
      </fieldset>
      {isError && <p className="mt-2 text-xs text-soft">The way couldn't be loaded.</p>}
      {track && track.points.length > 1 && (
        <Way
          key={`${pin.tracker_id} ${hours}`}
          points={track.points}
          onGhost={onGhost}
          onShowAll={() => onShowAll(track.points)}
        />
      )}
    </section>
  );
}

/** Counts the seconds, so you see that it's alive. */
function Heard({ pin }: { pin: Pin }) {
  const [now, setNow] = useState(() => Date.parse(pin.measured_at));
  useEffect(() => {
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <p className="figures text-xs text-soft">
      Heard from it {heardText(pin.measured_at, now)}.
      {pin.battery !== null && ` Battery at ${pin.battery}%.`}
    </p>
  );
}

type WayProps = {
  points: Schemas["Point"][];
  onGhost: Props["onGhost"];
  onShowAll: () => void;
};

/** Answers "where was it at 2 pm?" by sliding back along its way. */
function Way({ points, onGhost, onShowAll }: WayProps) {
  const { timeZone } = useHere();
  const first = Date.parse(points[0]?.at ?? "");
  const last = Date.parse(points.at(-1)?.at ?? "");
  const [chosen, setChosen] = useState<number | null>(null);
  const moment = Math.min(chosen ?? last, last);
  useEffect(() => () => onGhost(undefined), [onGhost]);

  function look(at: number) {
    // At the end it shows the present again, and follows it.
    const isNow = at >= last;
    setChosen(isNow ? null : at);
    onGhost(isNow ? undefined : placeAt(points, at));
  }
  return (
    <>
      <label className="mt-2 block">
        <span className="figures block text-xs">
          {chosen === null ? "Slide back to see where it was" : dateTime(moment, timeZone, last)}
        </span>
        <input
          type="range"
          min={first}
          max={last}
          step={(last - first) / 500}
          value={moment}
          aria-valuetext={dateTime(moment, timeZone, last)}
          onChange={(event) => look(Number(event.target.value))}
          className="w-full cursor-pointer accent-wall"
        />
      </label>
      <Button size="small" className="mt-1.5" onClick={onShowAll}>
        Show the whole way
      </Button>
    </>
  );
}

/** Between two known points, it's somewhere on the line. */
export function placeAt(points: Schemas["Point"][], moment: number): Place | undefined {
  const next = points.findIndex(({ at }) => Date.parse(at) >= moment);
  const [to, from] = [points[next], points[next - 1]];
  if (!to || !from) {
    return to ?? points.at(-1);
  }
  const [start, end] = [Date.parse(from.at), Date.parse(to.at)];
  const share = (moment - start) / (end - start || 1);
  return {
    lat: from.lat + (to.lat - from.lat) * share,
    lon: from.lon + (to.lon - from.lon) * share,
  };
}
