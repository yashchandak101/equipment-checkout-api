"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, Input } from "@/components/ui/field";

type Rental = Schemas["RentalDetail"];
type Props = { rental: Rental; open: boolean; onClose: () => void };

export function HandOverDialog({ rental, open, onClose }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title={`Hand over to ${rental.customer_name}`}
      description="Type or scan the tags of the items that they really take. Any item of the same kind will do."
    >
      <HandOverForm rental={rental} onClose={onClose} />
    </Dialog>
  );
}

function HandOverForm({ rental, onClose }: Omit<Props, "open">) {
  // One field for each item, filled in with the one that's booked.
  const places = rental.lines.flatMap((line) => {
    const booked = rental.booked_items.filter(({ product }) => product === line.product);
    return Array.from({ length: line.quantity }, (_, index) => ({
      name: line.quantity > 1 ? `${line.name}, ${index + 1} of ${line.quantity}` : line.name,
      tag: booked[index]?.asset_tag ?? "",
    }));
  });
  const [tags, setTags] = useState(places.map(({ tag }) => tag));
  const handOver = useChange({
    run: (asset_tags: string[]) =>
      unwrap(
        api.POST("/api/v1/rentals/{reference}/hand-over/", {
          params: { path: { reference: rental.reference } },
          body: { asset_tags },
        }),
      ),
    success: ({ customer_name }) => `${customer_name} has everything now.`,
    onDone: onClose,
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    handOver.mutate(tags.map((tag) => tag.trim().toUpperCase()));
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      {places.map(({ name }, index) => (
        <Field key={name} label={name}>
          {(control) => (
            <Input
              {...control}
              required
              autoComplete="off"
              value={tags[index]}
              onChange={(event) =>
                setTags(tags.map((tag, other) => (other === index ? event.target.value : tag)))
              }
              className="tag-text uppercase"
            />
          )}
        </Field>
      ))}
      <FormError>{handOver.isError && messageOf(handOver.error)}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Not now</Button>
        <Button type="submit" look="main" busy={handOver.isPending}>
          They have it
        </Button>
      </DialogButtons>
    </form>
  );
}
