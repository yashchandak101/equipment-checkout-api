"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { useHere, useNow } from "@/components/shell/context";
import { Select } from "@/components/ui/field";
import { More, Nothing, PageHeader, Waiting } from "@/components/ui/page";
import { EVENT_NAMES } from "@/lib/events";
import { day } from "@/lib/time";
import { EventRow } from "./item-screen";

type Event = Schemas["Event"];

export function ActivityScreen() {
  const { timeZone } = useHere();
  const now = useNow();
  const [type, setType] = useState<Event["type"] | "">("");
  const list = useInfiniteQuery({
    ...queries.activity({ type: type || undefined }),
    select: rowsOf,
  });

  return (
    <>
      <PageHeader
        title="Activity"
        lead="Everything that happened, by everyone. Nobody can change or delete a line of it."
        actions={
          <Select
            aria-label="What happened"
            className="sm:w-auto"
            value={type}
            onChange={(event) => setType(event.target.value as Event["type"] | "")}
          >
            <option value="">Everything</option>
            {Object.entries(EVENT_NAMES).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </Select>
        }
      />
      <Waiting list={list} />
      {list.data?.length === 0 && <Nothing>Nothing like that happened yet.</Nothing>}
      {byDay(list.data ?? [], timeZone).map(([name, events]) => (
        <section key={name} className="mb-8 gap-8 lg:grid lg:grid-cols-[9rem_minmax(0,1fr)]">
          <h2 className="figures py-2.5 font-semibold">{name}</h2>
          <ol>
            {events.map((event) => (
              <EventRow key={event.id} event={event} timeZone={timeZone} now={now} />
            ))}
          </ol>
        </section>
      ))}
      <More list={list} />
    </>
  );
}

function byDay(events: Event[], timeZone: string): [string, Event[]][] {
  return [...Map.groupBy(events, (event) => day(event.created_at, timeZone))];
}
