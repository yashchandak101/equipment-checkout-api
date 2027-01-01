"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { useNow } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { sayProblem } from "@/components/ui/messages";
import { ShownOnce } from "@/components/ui/shown-once";
import { Sideways } from "@/components/ui/sideways";
import { agoText } from "@/lib/time";

type NewTracker = Schemas["NewTracker"];

/** The device that says where an item is, on the item's own page. */
export function TrackerSection({ item }: { item: Schemas["AssetDetail"] }) {
  const now = useNow();
  const { data: tracker } = useQuery(queries.trackerOf(item.id));
  const [fresh, setFresh] = useState<NewTracker | null>(null);
  const options = { onDone: setFresh, onError: sayProblem };
  const add = useChange({
    run: () => unwrap(api.POST("/api/v1/trackers/", { body: { asset_tag: item.asset_tag } })),
    ...options,
  });
  const replaceKey = useChange({
    run: (id: number) =>
      unwrap(api.POST("/api/v1/trackers/{id}/new-key/", { params: { path: { id } } })),
    ...options,
  });
  const takeOff = useChange({
    run: (id: number) =>
      unwrap(
        api.PATCH("/api/v1/trackers/{id}/", {
          params: { path: { id } },
          body: { is_active: false },
        }),
      ),
    success: () => "Took the tracker off. Nobody accepts its positions any more.",
    onError: sayProblem,
  });

  return (
    <section className="mt-8">
      <h2 className="title mb-2 text-xl">Tracker</h2>
      {tracker === null && (
        <>
          <p className="mb-3 text-soft">
            There's no tracker on it. With one, you see it on the map, and you're warned when it
            leaves without a check-out.
          </p>
          <Button size="small" busy={add.isPending} onClick={() => add.mutate(undefined)}>
            Put a tracker on it
          </Button>
        </>
      )}
      {tracker && (
        <>
          <p className="border-t border-rule pt-2.5">
            {tracker.measured_at
              ? `Heard from it ${agoText(tracker.measured_at, now)}.`
              : "It hasn't said anything yet."}
            {tracker.battery !== null && ` Battery at ${tracker.battery}%.`}
          </p>
          {tracker.measured_at && (
            <p className="mt-1">
              <Link
                href={`/map?item=${item.id}`}
                className="font-semibold underline underline-offset-3"
              >
                See it on the map
              </Link>
            </p>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              size="small"
              busy={replaceKey.isPending}
              onClick={() => replaceKey.mutate(tracker.id)}
            >
              New key
            </Button>
            <Button
              size="small"
              busy={takeOff.isPending}
              onClick={() => takeOff.mutate(tracker.id)}
            >
              Take it off
            </Button>
          </div>
        </>
      )}
      <Dialog
        open={fresh !== null}
        onOpenChange={() => setFresh(null)}
        title="The tracker's key"
        description="The tracker sends this key with its positions. That's how we know which item it is on."
      >
        {fresh && (
          <ShownOnce what="key" secret={fresh.key} onClose={() => setFresh(null)}>
            <div>
              <p className="mb-1.5 font-semibold">Try it without a tracker</p>
              <Sideways label="An example" className="rounded-md bg-ink p-3 text-xs">
                <pre className="leading-relaxed text-enamel">{example(fresh)}</pre>
              </Sideways>
            </div>
          </ShownOnce>
        )}
      </Dialog>
    </section>
  );
}

const example = ({ address, key }: NewTracker) =>
  [
    `curl ${address} \\`,
    `  -H "Authorization: Bearer ${key}" \\`,
    `  -H "Content-Type: application/json" \\`,
    `  -d '{"positions": [{"at": "'$(date -u +%FT%TZ)'",`,
    `       "lat": 22.7533, "lon": 75.8937}]}'`,
  ].join("\n");
