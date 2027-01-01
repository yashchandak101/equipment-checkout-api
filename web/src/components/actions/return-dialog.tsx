"use client";

import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Checkbox, Field, FormError, TextArea } from "@/components/ui/field";
import { listText } from "@/lib/lists";
import { uploadPhoto } from "@/lib/photos";
import { PhotoField } from "./photo-field";
import { useChange } from "./use-change";

type CheckOut = Pick<Schemas["CheckOut"], "id" | "asset_tag" | "asset_name"> & {
  /** What went along with it. Only the list of check-outs knows, so others look it up. */
  parts?: string[];
};
type Props = { checkOut: CheckOut | null; onClose: () => void };

export function ReturnDialog({ checkOut, onClose }: Props) {
  return (
    <Dialog
      open={checkOut !== null}
      onOpenChange={(open) => !open && onClose()}
      title={checkOut ? `Return ${checkOut.asset_tag}` : "Return"}
      description={checkOut?.asset_name}
    >
      {checkOut && <ReturnForm checkOut={checkOut} onClose={onClose} />}
    </Dialog>
  );
}

function ReturnForm({ checkOut, onClose }: { checkOut: CheckOut; onClose: () => void }) {
  const [note, setNote] = useState("");
  const [needsRepair, setNeedsRepair] = useState(false);
  const [missing, setMissing] = useState<string[]>([]);
  const { data: details } = useQuery({
    ...queries.checkOut(checkOut.id),
    enabled: checkOut.parts === undefined,
  });
  const parts = checkOut.parts ?? details?.parts ?? [];
  const [photos, setPhotos] = useState<File[]>([]);
  // Trying again after a refusal doesn't send the same photos a second time.
  const uploads = useRef(new Map<File, Promise<string>>());
  const giveBack = useChange({
    run: async (body: Schemas["ReturnInputRequest"], key) => {
      const ids = await Promise.all(photos.map(upload));
      return unwrap(
        api.POST("/api/v1/checkouts/{id}/return/", {
          body: { ...body, photos: ids },
          params: { path: { id: checkOut.id }, header: { "Idempotency-Key": key } },
        }),
      );
    },
    success: ({ asset_tag }) => `Returned ${asset_tag}.`,
    onDone: onClose,
  });

  function upload(file: File): Promise<string> {
    const running = uploads.current.get(file) ?? uploadPhoto(file);
    uploads.current.set(file, running);
    running.catch(() => uploads.current.delete(file));
    return running;
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    giveBack.mutate({ condition_note: note.trim(), needs_maintenance: needsRepair, missing });
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      {parts.length > 0 && (
        <fieldset>
          <legend className="mb-2 font-semibold">Is all of this here?</legend>
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            {parts.map((part) => (
              <Checkbox
                key={part}
                label={part}
                checked={!missing.includes(part)}
                onChange={(event) =>
                  setMissing(
                    event.target.checked
                      ? missing.filter((other) => other !== part)
                      : [...missing, part],
                  )
                }
              />
            ))}
          </div>
          <p className="mt-2 text-xs text-soft">
            {missing.length > 0
              ? `Missing: ${listText(missing)}. You can charge for it when you close the rental.`
              : "Untick what's missing."}
          </p>
        </fieldset>
      )}
      <Field label="How is it?" hint="Optional. Everyone who looks at this item later sees it.">
        {(control) => (
          <TextArea
            {...control}
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder="Works fine, but the battery was low"
          />
        )}
      </Field>
      <PhotoField files={photos} onChange={setPhotos} />
      <Checkbox
        checked={needsRepair}
        onChange={(event) => setNeedsRepair(event.target.checked)}
        label={
          <>
            It needs repair.{" "}
            <span className="text-soft">Nobody can take it until a manager says it's fixed.</span>
          </>
        }
      />
      <FormError>{giveBack.isError && messageOf(giveBack.error)}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" look="main" busy={giveBack.isPending}>
          Return
        </Button>
      </DialogButtons>
    </form>
  );
}
