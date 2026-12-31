"use client";

import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { ItemCard } from "@/components/map/item-card";
import { type Draft, PlaceEditor, Places } from "@/components/map/places-editor";
import { Crosshair, type Streets, ToolMap } from "@/components/map/tool-map";
import { useHands, useSize, useView, zoomBy } from "@/components/map/use-view";
import {
  ALERT_TEXT,
  nearestHome,
  type Pin,
  speedText,
  whereText,
  type Zone,
} from "@/components/map/where";
import { useHere, useNow } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { sayProblem } from "@/components/ui/messages";
import { PageHeader } from "@/components/ui/page";
import { cx } from "@/lib/cx";
import { boxAround, moveBy, type Place, toScreen, type View, viewAround } from "@/lib/map";
import { agoText } from "@/lib/time";

/** For a company without any place or tracker yet: all of India. */
const START: View = { center: { lat: 22.5, lon: 79.5 }, zoom: 4.6 };

/** The card for one item, with the space around it. */
const CARD = 320;

type Props = { startWith: number | null; streets: Streets | null };

export function MapScreen({ startWith, streets }: Props) {
  const { data } = useSuspenseQuery(queries.map());
  const { pins, zones } = data;
  const [selectedId, setSelectedId] = useState(startWith);
  const selected = pins.find((pin) => pin.asset_id === selectedId);
  const [hours, setHours] = useState(24);
  const [ghost, setGhost] = useState<Place>();
  const [draft, setDraft] = useState<Draft | null>(null);
  const { data: track } = useQuery({
    ...queries.track(selected?.tracker_id ?? 0, hours),
    enabled: selected !== undefined,
  });

  const box = useRef<HTMLDivElement>(null);
  const size = useSize(box);
  const { view, isMoving, isTouched, follow, change } = useView();
  useHands(box, size, change);
  // The card lies on the map, except on a phone.
  const covered = selected && size.width > 600 ? CARD : 0;

  const everything = useMemo(() => placesToShow(pins, zones), [pins, zones]);
  // Again when something new appears, but not every time that something moves a bit.
  const contents = `${size.width} ${size.height} ${zones.length} ${pins.length}`;
  // biome-ignore lint/correctness/useExhaustiveDependencies: see above.
  useEffect(() => {
    if (!isTouched && size.width > 0) {
      follow(viewAround(selected ? [selected] : everything, size, covered) ?? START);
    }
  }, [contents, isTouched]);

  const { away, atHome, countAt } = useMemo(() => sortByHome(pins, zones), [pins, zones]);
  // What's at home hangs on the board, so it's only on the map if someone asks for it.
  const shown = selected && atHome.includes(selected) ? [...away, selected] : away;

  function select(pin: Pin | null) {
    setSelectedId(pin?.asset_id ?? null);
    setGhost(undefined);
    window.history.replaceState(null, "", pin ? `/map?item=${pin.asset_id}` : "/map");
    if (pin && view && !isInside(toScreen(pin, view, size), size)) {
      const room = size.width > 600 ? CARD / 2 : 0;
      change((now) => moveBy({ ...now, center: pin }, { x: room, y: 0 }));
    }
  }
  const show = (places: Place[]) => change((now) => viewAround(places, size, covered) ?? now);

  function edit(next: Draft, zone?: Zone) {
    select(null);
    setDraft(next);
    if (zone) {
      show(boxAround(zone, zone.radius));
    }
  }

  const moveMiddle = (center: Place) =>
    change(({ zoom }) => ({
      center: { lat: center.lat, lon: center.lon },
      zoom: Math.max(zoom, 13),
    }));

  return (
    <>
      <PageHeader
        title="Map"
        lead="Where everything with a tracker is right now. What's at home hangs on the board."
        actions={
          <Button onClick={() => show(everything)} disabled={everything.length === 0}>
            Show everything
          </Button>
        }
      />
      <div className="grid gap-x-8 gap-y-6 lg:grid-cols-[minmax(0,1fr)_19rem]">
        <div className="relative self-start lg:sticky lg:top-4">
          <ToolMap
            box={box}
            size={size}
            view={view}
            isMoving={isMoving}
            streets={streets}
            zones={zones.filter(({ id }) => id !== draft?.id)}
            countAt={countAt}
            pins={draft ? pins : shown}
            selected={selected}
            // While someone draws a place, a click on an item puts the place there.
            onSelect={draft ? (pin) => pin && moveMiddle(pin) : select}
            onZoomTo={show}
            trail={selected && track?.points}
            ghost={ghost}
          >
            {draft && view && <Crosshair radius={draft.radius} view={view} />}
          </ToolMap>
          <div className="absolute top-3 right-3 flex flex-col gap-1.5">
            <ZoomButton label="Zoom in" onClick={() => change((now) => zoomBy(1)(now, size))}>
              <path d="M10 4v12M4 10h12" />
            </ZoomButton>
            <ZoomButton label="Zoom out" onClick={() => change((now) => zoomBy(-1)(now, size))}>
              <path d="M4 10h12" />
            </ZoomButton>
          </div>
          {selected && (
            <div className="max-sm:mt-3 sm:absolute sm:bottom-3 sm:left-3 sm:w-76">
              <ItemCard
                pin={selected}
                zones={zones}
                hours={hours}
                onHours={setHours}
                onGhost={setGhost}
                onShowAll={show}
                onClose={() => select(null)}
              />
            </div>
          )}
        </div>
        <div className="flex min-w-0 flex-col gap-8">
          {draft && view ? (
            <PlaceEditor
              draft={draft}
              middle={view.center}
              onDraft={setDraft}
              onMiddle={moveMiddle}
              onClose={() => setDraft(null)}
            />
          ) : (
            <>
              <Alerts onSelect={(id) => select(pins.find((pin) => pin.asset_id === id) ?? null)} />
              <section aria-labelledby="away">
                <h2 id="away" className="title mb-2 text-lg">
                  Away
                </h2>
                <PinList pins={away} zones={zones} selected={selected} onSelect={select} />
                {away.length === 0 && (
                  <p className="border-t border-rule py-3 text-soft">
                    {pins.length > 0 ? "Everything is at home." : <NoTrackers />}
                  </p>
                )}
              </section>
              {atHome.length > 0 && (
                <details className="group">
                  <summary className="title flex cursor-pointer items-center justify-between text-lg">
                    At home
                    <span className="tag-text text-sm text-soft">
                      {atHome.length} {atHome.length === 1 ? "item" : "items"}
                    </span>
                  </summary>
                  <div className="mt-2">
                    <PinList pins={atHome} zones={zones} selected={selected} onSelect={select} />
                  </div>
                </details>
              )}
              <Places zones={zones} onEdit={edit} />
            </>
          )}
        </div>
      </div>
    </>
  );
}

const isInside = ({ x, y }: { x: number; y: number }, { width, height }: View2D) =>
  x > 40 && y > 40 && x < width - 40 && y < height - 40;
type View2D = { width: number; height: number };

/** The places where things are kept, and what's away. A limit can be a whole country. */
function placesToShow(pins: Pin[], zones: Zone[]): Place[] {
  const homes = zones.filter(({ kind }) => kind === "home");
  const places = [...homes.flatMap((zone) => boxAround(zone, zone.radius * 2)), ...pins];
  return places.length > 0 ? places : zones.flatMap((zone) => boxAround(zone, zone.radius));
}

function sortByHome(pins: Pin[], zones: Zone[]) {
  const countAt = new Map<number, number>();
  const [away, atHome]: [Pin[], Pin[]] = [[], []];
  for (const pin of pins) {
    const home = nearestHome(pin, zones);
    if (home?.meters === 0) {
      countAt.set(home.zone.id, (countAt.get(home.zone.id) ?? 0) + 1);
      atHome.push(pin);
    } else {
      away.push(pin);
    }
  }
  return { away, atHome, countAt };
}

function Alerts({ onSelect }: { onSelect: (assetId: number) => void }) {
  const { me } = useHere();
  const now = useNow();
  const { data: alerts } = useQuery(queries.openAlerts());
  const look = useChange({
    run: ({ id }: Schemas["Alert"]) =>
      unwrap(api.POST("/api/v1/alerts/{id}/seen/", { params: { path: { id } } })),
    onError: sayProblem,
  });
  if (!alerts?.length) {
    return null;
  }
  return (
    <section aria-labelledby="alerts">
      <h2 id="alerts" className="title mb-2 text-lg">
        Needs a look
      </h2>
      <ul className="flex flex-col gap-2">
        {alerts.map((alert) => (
          <li key={alert.id} className="rounded-md bg-late-wash p-3">
            <button
              type="button"
              onClick={() => onSelect(alert.asset_id)}
              className="block w-full cursor-pointer text-left"
            >
              <span className="block font-semibold">{alert.asset_name}</span>
              <span className="tag-text block text-soft">{alert.asset_tag}</span>
              <span className="mt-1 block">{ALERT_TEXT[alert.kind]}</span>
              <span className="block text-xs text-soft">
                Noticed {agoText(alert.started_at, now)}
              </span>
            </button>
            {alert.seen_by ? (
              <p className="mt-1.5 text-xs font-semibold">
                {alert.seen_by === me.full_name ? "You're" : `${alert.seen_by} is`} looking into it.
              </p>
            ) : (
              <Button
                size="small"
                className="mt-2"
                busy={look.isPending}
                onClick={() => look.mutate(alert)}
              >
                I'll look into it
              </Button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

const NoTrackers = () => (
  <>
    No tracker has said anything yet. To follow an item, open it in{" "}
    <Link href="/equipment" className="font-semibold text-ink underline underline-offset-3">
      Equipment
    </Link>{" "}
    and put a tracker on it.
  </>
);

type ListProps = {
  pins: Pin[];
  zones: Zone[];
  selected: Pin | undefined;
  onSelect: (pin: Pin | null) => void;
};

/** The same things as on the map, for whoever would rather read. */
function PinList({ pins, zones, selected, onSelect }: ListProps) {
  return (
    <ul>
      {pins.map((pin) => {
        const isSelected = pin === selected;
        return (
          <li key={pin.tracker_id} className="border-t border-rule">
            <button
              type="button"
              aria-pressed={isSelected}
              onClick={() => onSelect(isSelected ? null : pin)}
              className={cx(
                "flex w-full cursor-pointer gap-3 px-2 py-2 text-left",
                isSelected ? "bg-tape" : "hover:bg-enamel",
              )}
            >
              <span className="tag-text w-16 shrink-0">{pin.asset_tag}</span>
              <span className="min-w-0">
                <span className="block truncate">{pin.asset_name}</span>
                <span className={cx("block text-xs", isSelected ? "text-ink" : "text-soft")}>
                  {[
                    pin.holder_name,
                    whereText(pin, zones),
                    nearestHome(pin, zones)?.meters !== 0 && speedText(pin).toLowerCase(),
                  ]
                    .filter(Boolean)
                    .join(", ")}
                </span>
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function ZoomButton({
  label,
  onClick,
  children,
}: {
  label: string;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      className="grid size-9 cursor-pointer place-items-center rounded-md bg-paper text-ink shadow-[0_1px_0_rgb(6_30_28/45%)] hover:bg-enamel"
    >
      <svg
        viewBox="0 0 20 20"
        aria-hidden="true"
        className="size-5 fill-none stroke-current stroke-2"
      >
        {children}
      </svg>
    </button>
  );
}
