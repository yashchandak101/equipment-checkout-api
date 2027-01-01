"use client";

import { useState } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { useHere, useNow } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { say, sayProblem } from "@/components/ui/messages";
import { dateTime } from "@/lib/time";
import { IdDialog, idText } from "./id-form";

type Customer = Schemas["KnownCustomer"];

/** What the shop knows about a customer's ID. */
export function IdSection({ customer }: { customer: Customer }) {
  const { timeZone } = useHere();
  const now = useNow();
  const [isChecking, setIsChecking] = useState(false);
  const [photos, setPhotos] = useState<string[]>([]);
  const path = { id: customer.id };
  const look = useChange({
    run: () => unwrap(api.GET("/api/v1/customers/{id}/id-photos/", { params: { path } })),
    onDone: (found) => {
      setPhotos(found.map(({ url }) => url));
      if (found.length === 0) {
        say("The photos aren't ready yet. Try again in a moment.");
      }
    },
    onError: sayProblem,
  });
  const forget = useChange({
    run: () => unwrap(api.DELETE("/api/v1/customers/{id}/id-check/", { params: { path } })),
    success: () => "Erased what you kept about their ID.",
    onError: sayProblem,
  });
  const seen = customer.id_check;
  return (
    <div className="mt-8">
      <h2 className="title mb-3 text-xl">ID</h2>
      {seen ? (
        <>
          <p>{idText(seen)}</p>
          <p className="text-soft">
            {seen.seen_by} saw it {dateTime(seen.seen_at, timeZone, now)}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {seen.has_photos && (
              <Button size="small" busy={look.isPending} onClick={() => look.mutate(undefined)}>
                Open the photos
              </Button>
            )}
            <Button size="small" onClick={() => setIsChecking(true)}>
              Check it again
            </Button>
            <Button size="small" busy={forget.isPending} onClick={() => forget.mutate(undefined)}>
              Erase it
            </Button>
          </div>
        </>
      ) : (
        <>
          <p className="mb-3 text-soft">Nobody has looked at it yet.</p>
          <Button size="small" onClick={() => setIsChecking(true)}>
            Check their ID
          </Button>
        </>
      )}
      <IdDialog customer={customer} open={isChecking} onClose={() => setIsChecking(false)} />
      <Dialog
        open={photos.length > 0}
        onOpenChange={() => setPhotos([])}
        title={`The ID of ${customer.full_name}`}
        description="The history says that you opened this."
      >
        {photos.map((url) => (
          // biome-ignore lint/performance/noImgElement: the address only works for five minutes.
          <img key={url} src={url} alt="" className="mb-3 w-full rounded-md" />
        ))}
      </Dialog>
    </div>
  );
}
