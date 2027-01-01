"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { PhotoField } from "@/components/actions/photo-field";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, Input, Select } from "@/components/ui/field";
import { uploadPhoto } from "@/lib/photos";

export const ID_NAMES: Record<Schemas["IdKind"], string> = {
  DRIVING: "Driving licence",
  AADHAAR: "Aadhaar card",
  PAN: "PAN card",
  PASSPORT: "Passport",
  VOTER: "Voter ID",
};

/** "Driving licence ending in 4821". */
export const idText = ({ kind, ending }: { kind: Schemas["IdKind"]; ending: string }) =>
  `${ID_NAMES[kind]} ending in ${ending}`;

type Props = {
  customer: { id: number; full_name: string };
  submit: string;
  cancel: string;
  onCancel: () => void;
  onDone: () => void;
};

export function IdForm({ customer, submit, cancel, onCancel, onDone }: Props) {
  const [kind, setKind] = useState<Schemas["IdKind"]>("DRIVING");
  const [ending, setEnding] = useState("");
  const [photos, setPhotos] = useState<File[]>([]);
  const check = useChange({
    run: async (body: Schemas["IdCheckInputRequest"]) => {
      const ids = await Promise.all(photos.map(uploadPhoto));
      return unwrap(
        api.POST("/api/v1/customers/{id}/id-check/", {
          params: { path: { id: customer.id } },
          body: { ...body, photos: ids },
        }),
      );
    },
    success: ({ full_name }) => `You've seen ${full_name}'s ID.`,
    onDone,
  });
  const problems = check.error instanceof ApiError ? check.error.fields : {};
  const send = (event: FormEvent) => {
    event.preventDefault();
    check.mutate({ kind, ending });
  };
  return (
    <form onSubmit={send} className="flex flex-col gap-5">
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="What they showed you">
          {(control) => (
            <Select
              {...control}
              value={kind}
              onChange={(event) => setKind(event.target.value as Schemas["IdKind"])}
            >
              {Object.entries(ID_NAMES).map(([value, name]) => (
                <option key={value} value={value}>
                  {name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field
          label="Last four characters"
          hint="Only these. Kitroom never keeps the whole number."
          error={problems.ending}
        >
          {(control) => (
            <Input
              {...control}
              required
              minLength={4}
              maxLength={4}
              autoComplete="off"
              value={ending}
              onChange={(event) => setEnding(event.target.value)}
              className="tag-text uppercase"
            />
          )}
        </Field>
      </div>
      <PhotoField
        label="Photos of it"
        hint="You can leave these out. They're erased 30 days after everything is back, and the history says who opens them."
        files={photos}
        onChange={setPhotos}
      />
      <FormError>
        {check.isError && Object.keys(problems).length === 0 && messageOf(check.error)}
      </FormError>
      <DialogButtons>
        <Button onClick={onCancel}>{cancel}</Button>
        <Button type="submit" look="main" busy={check.isPending}>
          {submit}
        </Button>
      </DialogButtons>
    </form>
  );
}

type DialogProps = { customer: Props["customer"]; open: boolean; onClose: () => void };

export function IdDialog({ customer, open, onClose }: DialogProps) {
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title={`Check the ID of ${customer.full_name}`}
      description="Is the photo really them, and is the name the same?"
    >
      <IdForm
        customer={customer}
        submit="It's them"
        cancel="Cancel"
        onCancel={onClose}
        onDone={onClose}
      />
    </Dialog>
  );
}
