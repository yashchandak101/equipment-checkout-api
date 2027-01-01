"use client";

import { useInfiniteQuery, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { BookDialog } from "@/components/actions/book-dialog";
import { CheckOutDialog } from "@/components/actions/check-out-dialog";
import { ItemDialog } from "@/components/actions/item-dialog";
import { ItemPhotos } from "@/components/actions/photos";
import { ReturnDialog } from "@/components/actions/return-dialog";
import { useChange } from "@/components/actions/use-change";
import { Peg, type PegState } from "@/components/board/board";
import { TrackerSection } from "@/components/map/tracker-section";
import { useHere, useNow } from "@/components/shell/context";
import { initials } from "@/components/shell/nav";
import { Button } from "@/components/ui/button";
import { sayProblem } from "@/components/ui/messages";
import { More } from "@/components/ui/page";
import { sentenceFor } from "@/lib/events";
import { agoText, dateTime, day, dueText } from "@/lib/time";

type Asset = Schemas["AssetDetail"];

export function ItemScreen({ id }: { id: number }) {
  const { me, can, timeZone } = useHere();
  const now = useNow();
  const { data: item } = useSuspenseQuery(queries.asset(id));
  const { data: categories } = useQuery(queries.categories());
  const [open, setOpen] = useState<"check-out" | "book" | "edit" | null>(null);
  const close = () => setOpen(null);
  const category = categories?.find(({ slug }) => slug === item.category);

  return (
    <>
      <p className="mb-4 text-xs">
        <Link href="/equipment" className="text-soft underline underline-offset-3">
          All equipment
        </Link>
      </p>
      <header className="flex flex-wrap items-center gap-x-6 gap-y-5">
        <div
          className="pegboard grid size-28 shrink-0 place-items-center rounded-sm"
          style={{ "--peg": "5.5rem" } as React.CSSProperties}
        >
          <Peg shape={category?.shape ?? "case"} state={pegState(item, now)}>
            {tagFor(item)}
          </Peg>
        </div>
        <div className="min-w-0 grow">
          <p className="tag-text text-base text-soft">{item.asset_tag}</p>
          <h1 className="title text-3xl sm:text-4xl">{item.name}</h1>
          <p className="mt-1.5 text-base">
            <Whereabouts item={item} />
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <NextStep item={item} onCheckOut={() => setOpen("check-out")} />
          <Button onClick={() => setOpen("book")}>Book</Button>
          {can("manage_assets") && <Button onClick={() => setOpen("edit")}>Edit</Button>}
        </div>
      </header>

      <div className="mt-10 grid gap-x-14 gap-y-10 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex min-w-0 flex-col gap-10">
          <TwoWeeks id={id} />
          <ItemPhotos tag={item.asset_tag} />
          {can("view_reports") && <History id={id} />}
        </div>
        <aside>
          <h2 className="title mb-2 text-xl">Details</h2>
          <dl>
            <Detail name="Category">{category?.name ?? item.category}</Detail>
            <Detail name="Kept at">{item.location ?? "No fixed place"}</Detail>
            <Detail name="Serial number">
              <span className="figures">{item.serial_number || "None"}</span>
            </Detail>
            {item.purchase_date && <Detail name="Bought on">{longDate(item.purchase_date)}</Detail>}
            <Detail name="Added on">{dateTime(item.created_at, timeZone, now)}</Detail>
          </dl>
          <p className="border-t border-rule pt-3">
            <Link
              href={`/labels?item=${item.id}`}
              className="font-semibold underline underline-offset-3"
            >
              Print its label
            </Link>
          </p>
          {me.has_tracking && can("track_items") && <TrackerSection item={item} />}
        </aside>
      </div>

      <CheckOutDialog open={open === "check-out"} onOpenChange={close} item={item} />
      <BookDialog open={open === "book"} onOpenChange={close} item={item} />
      <ItemDialog open={open === "edit"} onOpenChange={close} item={item} />
    </>
  );
}

function pegState(item: Asset, now: number): PegState {
  if (item.status === "AVAILABLE") {
    return "here";
  }
  if (item.status === "MAINTENANCE" || !item.current_holder) {
    return "repair";
  }
  return Date.parse(item.current_holder.due_at) < now ? "late" : "out";
}

function longDate(date: string): string {
  return new Date(`${date}T00:00Z`).toLocaleDateString("en-IN", {
    timeZone: "UTC",
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

function Whereabouts({ item }: { item: Asset }) {
  const { me } = useHere();
  const now = useNow();
  if (item.status === "MAINTENANCE") {
    return <>It's being repaired.</>;
  }
  const holder = item.current_holder;
  if (!holder) {
    return <>{item.location ? `It's here. Its place is ${item.location}.` : "It's here."}</>;
  }
  const isLate = Date.parse(holder.due_at) < now;
  return (
    <>
      {holder.employee_code === me.employee_code ? "You have it" : `${holder.full_name} has it`},{" "}
      <span className={isLate ? "font-semibold text-late-ink" : undefined}>
        {dueText(holder.due_at, now)}
      </span>
      .
    </>
  );
}

/** The one button that fits what's going on with the item. */
function tagFor({ current_holder }: Asset): string {
  if (!current_holder) {
    return "Fix";
  }
  return current_holder.is_customer ? "Rent" : initials(current_holder.full_name);
}

function NextStep({ item, onCheckOut }: { item: Asset; onCheckOut: () => void }) {
  const { me, can } = useHere();
  const [isReturning, setIsReturning] = useState(false);
  const isMine = item.current_holder?.employee_code === me.employee_code;
  const mayReturn = item.status === "CHECKED_OUT" && (isMine || can("act_for_others"));
  const repaired = useChange({
    run: (id: number) =>
      unwrap(api.POST("/api/v1/assets/{id}/finish-maintenance/", { params: { path: { id } } })),
    success: ({ asset_tag }) => `${asset_tag} is fixed, and people can take it again.`,
    onError: sayProblem,
  });

  if (item.status === "AVAILABLE") {
    return (
      <Button look="main" onClick={onCheckOut}>
        Check out
      </Button>
    );
  }
  if (item.status === "MAINTENANCE") {
    return can("manage_assets") ? (
      <Button look="main" busy={repaired.isPending} onClick={() => repaired.mutate(item.id)}>
        It's fixed
      </Button>
    ) : null;
  }
  if (!mayReturn || !item.current_holder) {
    return null;
  }
  const checkOut = {
    id: item.current_holder.checkout_id,
    asset_tag: item.asset_tag,
    asset_name: item.name,
  };
  return (
    <>
      <Button look="main" onClick={() => setIsReturning(true)}>
        Return
      </Button>
      <ReturnDialog
        checkOut={isReturning ? checkOut : null}
        onClose={() => setIsReturning(false)}
      />
    </>
  );
}

function Detail({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-4 border-t border-rule py-2.5">
      <dt className="text-soft">{name}</dt>
      <dd className="min-w-0 text-right">{children}</dd>
    </div>
  );
}

const DAY = 24 * 60 * 60 * 1000;
const DAYS = 14;

/** When the item is taken, drawn to scale: each column is a day. */
function TwoWeeks({ id }: { id: number }) {
  const { timeZone } = useHere();
  const now = useNow();
  const { data: periods } = useQuery(queries.schedule(id));
  const end = now + DAYS * DAY;
  const place = (moment: number) =>
    `${((Math.min(Math.max(moment, now), end) - now) / (end - now)) * 100}%`;
  const shown = periods?.filter(({ starts_at }) => Date.parse(starts_at) < end) ?? [];

  return (
    <section>
      <h2 className="title mb-3 text-xl">The next two weeks</h2>
      <div className="relative h-12 overflow-hidden rounded-sm bg-paper ring-1 ring-rule">
        <div aria-hidden="true" className="absolute inset-0 grid grid-cols-14 divide-x divide-rule">
          {Array.from({ length: DAYS }, (_, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: the days never change places.
            <span key={index} />
          ))}
        </div>
        {shown.map(({ kind, starts_at, ends_at }) => {
          const from = Date.parse(starts_at);
          // Something late has no end in sight, so it takes up at least today.
          const until = Math.max(Date.parse(ends_at), now + DAY / 2);
          return (
            <span
              key={starts_at}
              className={`absolute inset-y-1.5 rounded-tag ${kind === "checked_out" ? "bg-wall" : "bg-tape"}`}
              style={{ left: place(from), right: `calc(100% - ${place(until)})` }}
            />
          );
        })}
      </div>
      <div aria-hidden="true" className="figures mt-1.5 flex justify-between text-xs text-soft">
        <span>Today</span>
        <span>{day(now + 7 * DAY, timeZone)}</span>
        <span>{day(end, timeZone)}</span>
      </div>
      {periods?.length === 0 ? (
        <p className="mt-3 text-soft">It's free the whole time.</p>
      ) : (
        <ul className="figures mt-3 flex flex-col gap-1">
          {periods?.map(({ kind, starts_at, ends_at }) => (
            <li key={starts_at} className="flex items-baseline gap-2">
              <span
                aria-hidden="true"
                className={`size-2.5 rounded-[2px] ${kind === "checked_out" ? "bg-wall" : "bg-tape ring-1 ring-ink/25"}`}
              />
              {kind === "checked_out"
                ? `Out now, due ${dateTime(ends_at, timeZone, now)}`
                : `Booked ${dateTime(starts_at, timeZone, now)} to ${dateTime(ends_at, timeZone, now)}`}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function History({ id }: { id: number }) {
  const { timeZone } = useHere();
  const now = useNow();
  const list = useInfiniteQuery({ ...queries.history(id), select: rowsOf });
  return (
    <section>
      <h2 className="title mb-2 text-xl">History</h2>
      {list.data?.length === 0 && (
        <p className="border-t border-rule py-3 text-soft">Nobody has taken it yet.</p>
      )}
      <ol>
        {list.data?.map((event) => (
          <EventRow key={event.id} event={event} item="it" timeZone={timeZone} now={now} />
        ))}
      </ol>
      <More list={list} />
    </section>
  );
}

type EventRowProps = { event: Schemas["Event"]; item?: string; timeZone: string; now: number };

export function EventRow({ event, item, timeZone, now }: EventRowProps) {
  const data = event.data as Record<string, unknown> | null;
  const note = typeof data?.condition_note === "string" ? data.condition_note : "";
  return (
    <li className="flex flex-wrap justify-between gap-x-6 gap-y-0.5 border-t border-rule py-2.5">
      <span>
        {event.actor && <strong className="font-semibold">{event.actor} </strong>}
        {sentenceFor(event, item)}
        {event.type === "checkout.returned" && note && (
          <span className="block text-soft">{note}</span>
        )}
      </span>
      <time
        dateTime={event.created_at}
        title={dateTime(event.created_at, timeZone, now)}
        className="figures text-soft"
      >
        {agoText(event.created_at, now)}
      </time>
    </li>
  );
}
