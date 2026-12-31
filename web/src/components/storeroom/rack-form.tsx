"use client";

import type { FormEvent } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/field";
import type { Rack } from "@/lib/storeroom";

/** A rack that someone is changing. The picture already shows it the way it will be. */
export type RackDraft = Omit<Rack, "id" | "spots"> & { id: number | null };

export const NEW_RACK: RackDraft = {
  id: null,
  name: "",
  rows: 3,
  columns: 4,
  x: 0,
  z: 1.5,
  turned: 0,
};

const STEP = 0.25;
const MOVES: { name: string; x: number; z: number }[] = [
  { name: "Left", x: -STEP, z: 0 },
  { name: "Right", x: STEP, z: 0 },
  { name: "Back", x: 0, z: -STEP },
  { name: "Front", x: 0, z: STEP },
];

type Props = { draft: RackDraft; onDraft: (draft: RackDraft) => void; onClose: () => void };

export function RackForm({ draft, onDraft, onClose }: Props) {
  const save = useChange({
    run: ({ id, ...body }: RackDraft) =>
      unwrap(
        id === null
          ? api.POST("/api/v1/racks/", { body })
          : api.PATCH("/api/v1/racks/{id}/", { params: { path: { id } }, body }),
      ),
    success: ({ name }) => `Saved ${name}.`,
    onDone: onClose,
  });
  const remove = useChange({
    run: (id: number) => unwrap(api.DELETE("/api/v1/racks/{id}/", { params: { path: { id } } })),
    success: () => `Removed ${draft.name}. What hung on it has no place now.`,
    onDone: onClose,
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(draft);
  }
  const number = (name: "rows" | "columns", label: string, most: number) => (
    <Field label={label}>
      {(control) => (
        <Input
          {...control}
          type="number"
          min={1}
          max={most}
          required
          value={draft[name] || ""}
          onChange={(event) => onDraft({ ...draft, [name]: Number(event.target.value) })}
        />
      )}
    </Field>
  );

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <h2 className="title text-lg">{draft.id === null ? "Add a rack" : "Change a rack"}</h2>
      <Field label="Name">
        {(control) => (
          <Input
            {...control}
            value={draft.name}
            onChange={(event) => onDraft({ ...draft, name: event.target.value })}
            required
            maxLength={40}
          />
        )}
      </Field>
      <div className="grid grid-cols-2 gap-3">
        {number("rows", "Rows", 6)}
        {number("columns", "Hooks in a row", 16)}
      </div>
      <fieldset>
        <legend className="mb-1.5 font-semibold">Move it</legend>
        <div className="flex flex-wrap gap-1.5">
          {MOVES.map(({ name, x, z }) => (
            <Button
              key={name}
              size="small"
              onClick={() => onDraft({ ...draft, x: draft.x + x, z: draft.z + z })}
            >
              {name}
            </Button>
          ))}
          <Button
            size="small"
            onClick={() => onDraft({ ...draft, turned: (draft.turned + 15) % 360 })}
          >
            Turn
          </Button>
        </div>
      </fieldset>
      <FormError>
        {(save.isError && messageOf(save.error)) || (remove.isError && messageOf(remove.error))}
      </FormError>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" look="main" busy={save.isPending}>
          Save
        </Button>
        <Button onClick={onClose}>Cancel</Button>
        {draft.id !== null && (
          <Button
            look="quiet"
            className="ml-auto"
            busy={remove.isPending}
            onClick={() => draft.id !== null && remove.mutate(draft.id)}
          >
            Remove
          </Button>
        )}
      </div>
    </form>
  );
}
