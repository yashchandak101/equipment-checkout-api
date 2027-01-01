"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Checkbox, Field, FormError, Input, Select, TextArea } from "@/components/ui/field";
import { STATE_CHOICES } from "@/lib/states";

type Customer = Schemas["KnownCustomer"];
type Props = { customer: Customer; open: boolean; onClose: () => void };

export function CustomerDialog({ customer, open, onClose }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title={`Change ${customer.full_name}`}
      description="Old invoices keep what was on them."
    >
      <CustomerForm customer={customer} onClose={onClose} />
    </Dialog>
  );
}

function CustomerForm({ customer, onClose }: Omit<Props, "open">) {
  const [isBlocked, setIsBlocked] = useState(customer.is_blocked ?? false);
  const save = useChange({
    run: (body: Schemas["PatchedCustomerRequest"]) =>
      unwrap(api.PATCH("/api/v1/customers/{id}/", { params: { path: { id: customer.id } }, body })),
    success: ({ full_name }) => `Saved ${full_name}.`,
    onDone: onClose,
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = (name: string) => String(form.get(name) ?? "").trim();
    save.mutate({
      full_name: read("full_name"),
      phone: read("phone"),
      email: read("email"),
      address: read("address"),
      state: read("state") as Schemas["State"],
      gstin: read("gstin").toUpperCase(),
      note: read("note"),
      is_blocked: isBlocked,
    });
  };
  const problems = save.error instanceof ApiError ? save.error.fields : {};
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Name" error={problems.full_name}>
          {(control) => (
            <Input {...control} name="full_name" required defaultValue={customer.full_name} />
          )}
        </Field>
        <Field label="Phone" error={problems.phone}>
          {(control) => (
            <Input {...control} name="phone" type="tel" required defaultValue={customer.phone} />
          )}
        </Field>
      </div>
      <Field label="Email" error={problems.email}>
        {(control) => (
          <Input {...control} name="email" type="email" defaultValue={customer.email} />
        )}
      </Field>
      <Field label="Address" error={problems.address}>
        {(control) => (
          <TextArea {...control} name="address" rows={2} defaultValue={customer.address} />
        )}
      </Field>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="State">
          {(control) => (
            <Select {...control} name="state" defaultValue={customer.state}>
              {STATE_CHOICES.map(({ code, name }) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="GST number" hint="Only for companies." error={problems.gstin}>
          {(control) => (
            <Input {...control} name="gstin" maxLength={15} defaultValue={customer.gstin} />
          )}
        </Field>
      </div>
      <Field label="Note" hint="Only your colleagues see this." error={problems.note}>
        {(control) => (
          <TextArea {...control} name="note" maxLength={1000} defaultValue={customer.note} />
        )}
      </Field>
      <Checkbox
        checked={isBlocked}
        onChange={(event) => setIsBlocked(event.target.checked)}
        label="Don't rent to them any more, online either"
      />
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
