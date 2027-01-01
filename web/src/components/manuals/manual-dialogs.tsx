"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { controlClass, Field, FormError, Input } from "@/components/ui/field";
import { cx } from "@/lib/cx";
import { ACCEPTED, addManual, problemWith, titleFrom } from "@/lib/manuals";

type Manual = Schemas["Document"];
type Closing = { onClose: () => void };

export function AddManualDialog({ open, onClose }: Closing & { open: boolean }) {
  return (
    <Dialog
      open={open}
      onOpenChange={onClose}
      title="Add a manual"
      description="Everyone at your company can read it and find answers in it."
    >
      <AddForm onClose={onClose} />
    </Dialog>
  );
}

function AddForm({ onClose }: Closing) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const problem = file ? problemWith(file) : undefined;
  const add = useChange({
    run: ({ file, title }: { file: File; title: string }) => addManual(file, title),
    success: ({ title }) => `Added ${title}. Its text can be found in a few seconds.`,
    onDone: onClose,
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (file && !problem) {
      add.mutate({ file, title });
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <Field label="File" hint="PDF, Word, Markdown or text, up to 25 MB." error={problem}>
        {(control) => (
          <input
            {...control}
            type="file"
            accept={ACCEPTED.join(",")}
            required
            className={cx(
              controlClass,
              "cursor-pointer py-1.5 file:mr-3 file:cursor-pointer file:rounded-sm file:border-0 file:bg-enamel file:px-2.5 file:py-1 file:font-semibold file:text-ink",
            )}
            onChange={(event) => {
              const chosen = event.target.files?.[0] ?? null;
              setFile(chosen);
              // What someone has typed stays.
              if (chosen && (!title || (file && title === titleFrom(file.name)))) {
                setTitle(titleFrom(chosen.name));
              }
            }}
          />
        )}
      </Field>
      <Field label="Title">
        {(control) => (
          <Input
            {...control}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            required
            maxLength={200}
          />
        )}
      </Field>
      <FormError>{add.isError && messageOf(add.error)}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" look="main" busy={add.isPending}>
          Add manual
        </Button>
      </DialogButtons>
    </form>
  );
}

export function EditManualDialog({ manual, onClose }: Closing & { manual: Manual | null }) {
  return (
    <Dialog open={manual !== null} onOpenChange={onClose} title="Edit a manual">
      {manual && <EditForm manual={manual} onClose={onClose} />}
    </Dialog>
  );
}

function EditForm({ manual, onClose }: Closing & { manual: Manual }) {
  const params = { path: { id: manual.id } };
  const [title, setTitle] = useState(manual.title);
  const save = useChange({
    run: (body: { title: string }) =>
      unwrap(api.PATCH("/api/v1/documents/{id}/", { params, body })),
    success: ({ title }) => `Saved ${title}.`,
    onDone: onClose,
  });
  const remove = useChange({
    run: () => unwrap(api.DELETE("/api/v1/documents/{id}/", { params })),
    success: () => `Removed ${manual.title}.`,
    onDone: onClose,
  });
  const error = save.error ?? remove.error;
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate({ title });
      }}
      className="flex flex-col gap-5"
    >
      <Field label="Title">
        {(control) => (
          <Input
            {...control}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            required
            maxLength={200}
          />
        )}
      </Field>
      <FormError>{error ? messageOf(error) : null}</FormError>
      <DialogButtons>
        <Button
          look="danger"
          className="sm:mr-auto"
          busy={remove.isPending}
          onClick={() => remove.mutate(undefined)}
        >
          Remove
        </Button>
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" look="main" busy={save.isPending}>
          Save
        </Button>
      </DialogButtons>
    </form>
  );
}
