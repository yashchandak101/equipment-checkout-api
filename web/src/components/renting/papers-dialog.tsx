"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Checkbox, Field, FormError, TextArea } from "@/components/ui/field";

type Shop = Schemas["Shop"];
type Props = { shop: Shop; open: boolean; onClose: () => void };

const EXAMPLE = `1. Check the items before you leave. If something is wrong, tell us right away.
2. Only you use the items. You don't lend or rent them to anyone else.
3. If something is stolen, go to the police first, and then call us on the same day.
4. Keep the items dry, and never leave them in a parked car.
5. Delete your own pictures. We format every memory card that comes back.`;

export function PapersDialog({ shop, open, onClose }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title="Before customers get anything"
      description="For the day when something doesn't come back."
    >
      <PapersForm shop={shop} onClose={onClose} />
    </Dialog>
  );
}

function PapersForm({ shop, onClose }: Omit<Props, "open">) {
  const [needsSignature, setNeedsSignature] = useState(shop.needs_signature);
  const [needsId, setNeedsId] = useState(shop.needs_id);
  const [terms, setTerms] = useState(shop.terms);
  const save = useChange({
    run: (body: Schemas["PatchedShopRequest"]) => unwrap(api.PATCH("/api/v1/shop/", { body })),
    success: () => "Saved what customers need.",
    onDone: onClose,
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate({ needs_signature: needsSignature, needs_id: needsId, terms: terms.trim() });
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <Checkbox
        checked={needsId}
        onChange={(event) => setNeedsId(event.target.checked)}
        label={
          <>
            Someone looks at their ID.{" "}
            <span className="text-soft">Once for each customer. Next time, you know them.</span>
          </>
        }
      />
      <Checkbox
        checked={needsSignature}
        onChange={(event) => setNeedsSignature(event.target.checked)}
        label={
          <>
            They sign an agreement.{" "}
            <span className="text-soft">
              At your counter, or at home on their own page. Items, serial numbers, days and amounts
              are in it already.
            </span>
          </>
        }
      />
      {needsSignature && (
        <div>
          <Field
            label="Your own rules"
            hint="They come after that. Have someone look at them who knows the law."
          >
            {(control) => (
              <TextArea
                {...control}
                rows={8}
                maxLength={10_000}
                value={terms}
                onChange={(event) => setTerms(event.target.value)}
              />
            )}
          </Field>
          {terms.trim() === "" && (
            <Button size="small" onClick={() => setTerms(EXAMPLE)} className="mt-3">
              Start with an example
            </Button>
          )}
        </div>
      )}
      <FormError>{save.isError && messageOf(save.error)}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" look="main" busy={save.isPending}>
          Save
        </Button>
      </DialogButtons>
    </form>
  );
}
