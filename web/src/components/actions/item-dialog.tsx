"use client";

import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useHere, useNow } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, Input, Select } from "@/components/ui/field";
import { toFieldValue } from "@/lib/time";
import { useChange } from "./use-change";

type Asset = Schemas["Asset"];
type Props = { open: boolean; onOpenChange: (open: boolean) => void; item?: Asset };

export function ItemDialog(props: Props) {
  return (
    <Dialog
      open={props.open}
      onOpenChange={props.onOpenChange}
      title={props.item ? "Edit item" : "Add an item"}
    >
      <ItemForm {...props} />
    </Dialog>
  );
}

function ItemForm({ item, onOpenChange }: Props) {
  const { timeZone } = useHere();
  const now = useNow();
  const categories = useQuery(queries.categories());
  const locations = useQuery(queries.locations());
  const [form, setForm] = useState({
    asset_tag: item?.asset_tag ?? "",
    name: item?.name ?? "",
    category: item?.category ?? "",
    location: item?.location ?? "",
    serial_number: item?.serial_number ?? "",
    purchase_date: item ? (item.purchase_date ?? "") : toFieldValue(now, timeZone).slice(0, 10),
  });

  const save = useChange({
    run: (body: Schemas["AssetRequest"]) =>
      item
        ? unwrap(api.PATCH("/api/v1/assets/{id}/", { body, params: { path: { id: item.id } } }))
        : unwrap(api.POST("/api/v1/assets/", { body })),
    success: ({ asset_tag }) => (item ? `Saved ${asset_tag}.` : `Added ${asset_tag}.`),
    onDone: () => onOpenChange(false),
  });
  const errors = save.error instanceof ApiError ? save.error.fields : {};
  const hasFieldErrors = Object.keys(errors).length > 0;

  const connect = (name: keyof typeof form) => ({
    value: form[name],
    onChange: (event: { target: { value: string } }) =>
      setForm((before) => ({ ...before, [name]: event.target.value })),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate({
      ...form,
      location: form.location || null,
      purchase_date: form.purchase_date || null,
    });
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <Field label="Name" error={errors.name}>
        {(control) => (
          <Input
            {...control}
            {...connect("name")}
            required
            maxLength={120}
            placeholder="Sony FX3"
          />
        )}
      </Field>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field
          label="Tag"
          hint={item ? "What's written on its label." : "Leave it empty for the next number."}
          error={errors.asset_tag}
        >
          {(control) => (
            <Input
              {...control}
              {...connect("asset_tag")}
              required={Boolean(item)}
              maxLength={32}
              placeholder="CAM-014"
            />
          )}
        </Field>
        <Field label="Category" error={errors.category}>
          {(control) => (
            <Select {...control} {...connect("category")} required>
              <option value="">Choose one</option>
              {categories.data?.map(({ slug, name }) => (
                <option key={slug} value={slug}>
                  {name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Kept at" error={errors.location}>
          {(control) => (
            <Select {...control} {...connect("location")}>
              <option value="">No fixed place</option>
              {locations.data?.map(({ id, name }) => (
                <option key={id} value={name}>
                  {name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Bought on" error={errors.purchase_date}>
          {(control) => <Input {...control} {...connect("purchase_date")} type="date" />}
        </Field>
      </div>
      <Field label="Serial number" hint="Optional." error={errors.serial_number}>
        {(control) => <Input {...control} {...connect("serial_number")} maxLength={64} />}
      </Field>
      <FormError>{save.isError && !hasFieldErrors && messageOf(save.error)}</FormError>
      <DialogButtons>
        <Button onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button type="submit" look="main" busy={save.isPending}>
          {item ? "Save" : "Add item"}
        </Button>
      </DialogButtons>
    </form>
  );
}
