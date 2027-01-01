"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { useHere } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Checkbox, Field, FormError, Input, Select, TextArea } from "@/components/ui/field";
import { today } from "@/lib/days";
import { STATE_CHOICES } from "@/lib/states";
import { type ClosedDays, ClosedDaysFields, holidaysOf } from "./closed-days";

type Shop = Schemas["Shop"];
type Props = {
  shop: Shop;
  open: boolean;
  /** Someone pressed "Open the shop", so that box is ticked already. */
  isOpening?: boolean;
  onClose: () => void;
};

export function ShopDialog({ shop, open, isOpening = false, onClose }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title={isOpening ? "Open the shop" : "Shop settings"}
      description="Customers see these, and your invoices use them."
    >
      <ShopForm shop={shop} isOpening={isOpening} onClose={onClose} />
    </Dialog>
  );
}

function ShopForm({ shop, isOpening, onClose }: Omit<Props, "open">) {
  const { timeZone, me } = useHere();
  const [isOpen, setIsOpen] = useState(shop.is_open || Boolean(isOpening));
  const [closed, setClosed] = useState<ClosedDays>({
    weekdays: shop.closed_weekdays,
    holidays: shop.holidays,
    next: "",
  });
  const save = useChange({
    run: (body: Schemas["PatchedShopRequest"]) => unwrap(api.PATCH("/api/v1/shop/", { body })),
    success: ({ is_open }) =>
      is_open === shop.is_open ? "Saved." : is_open ? "The shop is open." : "The shop is closed.",
    onDone: onClose,
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = (name: string) => String(form.get(name) ?? "").trim();
    save.mutate({
      is_open: isOpen,
      about: read("about"),
      address: read("address"),
      phone: read("phone"),
      opens_at: read("opens_at"),
      closes_at: read("closes_at"),
      closed_weekdays: closed.weekdays,
      holidays: holidaysOf(closed),
      state: read("state") as Schemas["State"],
      legal_name: read("legal_name"),
      gstin: read("gstin").toUpperCase(),
      upi_id: read("upi_id"),
      whatsapp: read("whatsapp"),
      orders_email: read("orders_email"),
      free_cancellation_hours: Number(read("free_cancellation_hours")),
    });
  };
  const problems = save.error instanceof ApiError ? save.error.fields : {};
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <Checkbox
        checked={isOpen}
        onChange={(event) => setIsOpen(event.target.checked)}
        label="Customers can visit the shop and rent"
      />
      {!shop.can_be_paid && (
        <p className="text-soft">
          Customers can't pay online yet. They ask for things instead, and you say yes or no. To
          change that, connect Razorpay in the settings.
        </p>
      )}
      {problems.is_open && <FormError>{problems.is_open}</FormError>}
      <Field label="About your shop" error={problems.about}>
        {(control) => (
          <TextArea {...control} name="about" maxLength={2000} defaultValue={shop.about} />
        )}
      </Field>
      <Field label="Where customers pick things up" error={problems.address}>
        {(control) => <TextArea {...control} name="address" rows={2} defaultValue={shop.address} />}
      </Field>
      <div className="grid gap-5 sm:grid-cols-3">
        <Field label="Phone" error={problems.phone}>
          {(control) => <Input {...control} name="phone" type="tel" defaultValue={shop.phone} />}
        </Field>
        <Field label="Opens at" error={problems.opens_at}>
          {(control) => (
            <Input
              {...control}
              name="opens_at"
              type="time"
              required
              defaultValue={shop.opens_at.slice(0, 5)}
            />
          )}
        </Field>
        <Field label="Closes at" error={problems.closes_at}>
          {(control) => (
            <Input
              {...control}
              name="closes_at"
              type="time"
              required
              defaultValue={shop.closes_at.slice(0, 5)}
            />
          )}
        </Field>
      </div>
      <ClosedDaysFields
        value={closed}
        onChange={setClosed}
        today={today(timeZone)}
        problems={problems}
      />
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Legal name" hint="For invoices." error={problems.legal_name}>
          {(control) => (
            <Input {...control} name="legal_name" maxLength={120} defaultValue={shop.legal_name} />
          )}
        </Field>
        <Field label="State" error={problems.state}>
          {(control) => (
            <Select {...control} name="state" defaultValue={shop.state}>
              {STATE_CHOICES.map(({ code, name }) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="GST number" hint="Without one, no GST is charged." error={problems.gstin}>
          {(control) => (
            <Input {...control} name="gstin" maxLength={15} defaultValue={shop.gstin} />
          )}
        </Field>
        <Field
          label="UPI ID"
          hint="Such as name@bank. Customers scan the right amount from your screen."
          error={problems.upi_id}
        >
          {(control) => (
            <Input
              {...control}
              name="upi_id"
              maxLength={80}
              autoComplete="off"
              defaultValue={shop.upi_id}
            />
          )}
        </Field>
        <Field
          label="WhatsApp number"
          hint="Customers can write to you from their page."
          error={problems.whatsapp}
        >
          {(control) => (
            <Input
              {...control}
              name="whatsapp"
              type="tel"
              autoComplete="off"
              defaultValue={shop.whatsapp}
            />
          )}
        </Field>
        <Field
          label="Email for new orders"
          hint="Otherwise, you only see them here."
          error={problems.orders_email}
        >
          {(control) => (
            <Input
              {...control}
              name="orders_email"
              type="email"
              // Customers wait for an answer. So a new shop hears about them from the start.
              defaultValue={shop.orders_email || (isOpening ? me.email : "")}
            />
          )}
        </Field>
        <Field
          label="Free to cancel until"
          hint="This many hours before the pickup."
          error={problems.free_cancellation_hours}
        >
          {(control) => (
            <Input
              {...control}
              name="free_cancellation_hours"
              type="number"
              min={0}
              max={720}
              required
              defaultValue={shop.free_cancellation_hours}
            />
          )}
        </Field>
      </div>
      <FormError>
        {save.isError && Object.keys(problems).length === 0 && messageOf(save.error)}
      </FormError>
      <DialogButtons>
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" look="main" busy={save.isPending}>
          Save
        </Button>
      </DialogButtons>
    </form>
  );
}
