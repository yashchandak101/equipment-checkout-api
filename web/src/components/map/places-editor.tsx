"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input, Select } from "@/components/ui/field";
import { distanceText, type Place, placeText, readPlace } from "@/lib/map";
import type { Zone } from "./where";

/** The circle that someone is drawing. Its middle is always the middle of the map. */
export type Draft = Pick<Zone, "name" | "kind" | "radius"> & { id: number | null };
export const NEW_PLACE: Draft = { id: null, name: "", kind: "home", radius: 200 };

type ListProps = { zones: Zone[]; onEdit: (draft: Draft, zone?: Zone) => void };

export function Places({ zones, onEdit }: ListProps) {
  return (
    <section>
      <h2 className="title mb-1 text-lg">Places</h2>
      <p className="mb-3 text-xs text-soft">
        Say where things are kept, and how far they may go. Kitroom warns you when something leaves
        without a check-out.
      </p>
      <ul>
        {zones.map((zone) => (
          <li key={zone.id} className="flex items-center gap-3 border-t border-rule py-2">
            <span className="min-w-0 grow">
              <span className="block truncate font-semibold">{zone.name}</span>
              <span className="block text-xs text-soft">
                {zone.kind === "home" ? "Things are kept here" : "Nothing may leave this area"},{" "}
                {distanceText(zone.radius)} around
              </span>
            </span>
            <Button size="small" onClick={() => onEdit(zone, zone)}>
              Edit<span className="sr-only"> {zone.name}</span>
            </Button>
          </li>
        ))}
      </ul>
      <div className="border-t border-rule pt-3">
        <Button size="small" onClick={() => onEdit(NEW_PLACE)}>
          Add a place
        </Button>
      </div>
    </section>
  );
}

type EditorProps = {
  draft: Draft;
  middle: Place;
  onDraft: (draft: Draft) => void;
  onMiddle: (place: Place) => void;
  onClose: () => void;
};

export function PlaceEditor({ draft, middle, onDraft, onMiddle, onClose }: EditorProps) {
  // What someone types stays as it is, until the map moves away from it.
  const [typed, setTyped] = useState<string | null>(null);
  const typedPlace = typed === null ? null : readPlace(typed);
  const isTyped = typedPlace && placeText(typedPlace) === placeText(middle);
  const [problem, setProblem] = useState("");

  const save = useChange({
    run: (body: Omit<Zone, "id">) =>
      unwrap(
        draft.id === null
          ? api.POST("/api/v1/zones/", { body })
          : api.PATCH("/api/v1/zones/{id}/", { params: { path: { id: draft.id } }, body }),
      ),
    success: ({ name }) => `Saved ${name}.`,
    onDone: onClose,
  });
  const remove = useChange({
    run: (id: number) => unwrap(api.DELETE("/api/v1/zones/{id}/", { params: { path: { id } } })),
    success: () => `Removed ${draft.name}.`,
    onDone: onClose,
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const { id: _, ...rest } = draft;
    save.mutate({
      ...rest,
      lat: Number(middle.lat.toFixed(6)),
      lon: Number(middle.lon.toFixed(6)),
    });
  }

  function goWhereIAm() {
    setProblem("");
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => onMiddle({ lat: coords.latitude, lon: coords.longitude }),
      () => setProblem("Your browser didn't say where you are."),
      { enableHighAccuracy: true, timeout: 10_000 },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <div>
        <h2 className="title text-lg">{draft.id === null ? "Add a place" : "Change a place"}</h2>
        <p className="mt-1 text-xs text-soft">
          Move the map until the yellow circle is where you want it.
        </p>
      </div>
      <Field label="Name">
        {(control) => (
          <Input
            {...control}
            value={draft.name}
            onChange={(event) => onDraft({ ...draft, name: event.target.value })}
            required
            maxLength={60}
          />
        )}
      </Field>
      <Field label="What is it?">
        {(control) => (
          <Select
            {...control}
            value={draft.kind}
            onChange={(event) => onDraft({ ...draft, kind: event.target.value as Zone["kind"] })}
          >
            <option value="home">Things are kept here</option>
            <option value="limit">Nothing may leave this area</option>
          </Select>
        )}
      </Field>
      <Field label={<>How large: {distanceText(draft.radius)} around the middle</>}>
        {(control) => (
          <input
            {...control}
            type="range"
            min={Math.log(50)}
            max={Math.log(200_000)}
            step={0.01}
            value={Math.log(draft.radius)}
            aria-valuetext={distanceText(draft.radius)}
            onChange={(event) =>
              onDraft({ ...draft, radius: rounded(Math.exp(Number(event.target.value))) })
            }
            className="w-full cursor-pointer accent-wall"
          />
        )}
      </Field>
      <Field
        label="Coordinates of the middle"
        hint="You can paste them from another map."
        error={typed !== null && !typedPlace ? "Write them like 22.7533, 75.8937." : undefined}
      >
        {(control) => (
          <Input
            {...control}
            value={typed !== null && (!typedPlace || isTyped) ? typed : placeText(middle)}
            onChange={(event) => {
              setTyped(event.target.value);
              const place = readPlace(event.target.value);
              if (place) {
                onMiddle(place);
              }
            }}
            onBlur={() => setTyped(null)}
            inputMode="text"
          />
        )}
      </Field>
      <Button size="small" className="self-start" onClick={goWhereIAm}>
        Use where I am
      </Button>
      <FormError>
        {problem ||
          (save.isError && messageOf(save.error)) ||
          (remove.isError && messageOf(remove.error))}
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

/** Two digits are enough: 230 meters, 4500 meters. */
function rounded(meters: number): number {
  const step = 10 ** Math.max(Math.floor(Math.log10(meters)) - 1, 1);
  return Math.round(meters / step) * step;
}
