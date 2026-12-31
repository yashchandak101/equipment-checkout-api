"use client";

import { type FormEvent, useState } from "react";
import type { Item } from "@/components/board/board";
import { Button } from "@/components/ui/button";
import { Field, FormError, Select } from "@/components/ui/field";
import { type Hook, placesOf, placeText, type Rack } from "@/lib/storeroom";

type Props = {
  racks: Rack[];
  held: Item | null;
  homeless: Item[];
  onHold: (item: Item | null) => void;
  onHang: (item: Item, to: Hook | null) => void;
  onEdit: (rack: Rack) => void;
  onAdd: () => void;
  onDone: () => void;
};

const MOST_SHOWN = 12;

/** Everything about moving things, also for people who don't use a mouse. */
export function ArrangePanel(props: Props) {
  const { racks, held, homeless, onHold, onEdit, onAdd, onDone } = props;
  return (
    <div className="flex flex-col gap-7">
      <section aria-live="polite">
        <h2 className="title mb-1 text-lg">
          {held ? `${held.asset_tag} is in your hand` : "Rearrange"}
        </h2>
        {held ? (
          <InYourHand key={held.id} {...props} held={held} />
        ) : (
          <p className="text-soft">
            Click on an item to take it off, and then on the hook where it belongs. If something
            hangs there, the two swap places.
          </p>
        )}
        {!held && (
          <Button look="main" className="mt-4" onClick={onDone}>
            Done
          </Button>
        )}
      </section>
      {homeless.length > 0 && (
        <section>
          <h2 className="title mb-1 text-lg">Without a place</h2>
          <ul>
            {homeless.slice(0, MOST_SHOWN).map((item) => (
              <li
                key={item.id}
                className="flex items-center justify-between gap-3 border-t border-rule py-1.5"
              >
                <span className="min-w-0 truncate">
                  <span className="tag-text mr-2 text-soft">{item.asset_tag}</span>
                  {item.name}
                </span>
                <Button size="small" disabled={held?.id === item.id} onClick={() => onHold(item)}>
                  Take<span className="sr-only"> {item.asset_tag}</span>
                </Button>
              </li>
            ))}
          </ul>
          {homeless.length > MOST_SHOWN && (
            <p className="border-t border-rule pt-2 text-xs text-soft">
              And {homeless.length - MOST_SHOWN} more. They show up here once these have a place.
            </p>
          )}
        </section>
      )}
      <section>
        <h2 className="title mb-1 text-lg">Racks</h2>
        <ul>
          {racks.map((rack) => (
            <li
              key={rack.id}
              className="flex items-center justify-between gap-3 border-t border-rule py-1.5"
            >
              <span className="min-w-0 truncate">
                {rack.name}{" "}
                <span className="figures text-xs text-soft">
                  {rack.spots.length} of {rack.rows * rack.columns} hooks used
                </span>
              </span>
              <Button size="small" onClick={() => onEdit(rack)}>
                Edit<span className="sr-only"> {rack.name}</span>
              </Button>
            </li>
          ))}
        </ul>
        <div className="border-t border-rule pt-3">
          <Button size="small" onClick={onAdd}>
            Add a rack
          </Button>
        </div>
      </section>
    </div>
  );
}

const upTo = (last: number) => Array.from({ length: last }, (_, index) => index + 1);

function InYourHand({ racks, held, onHold, onHang }: Props & { held: Item }) {
  const before = placesOf(racks).get(held.id);
  const [place, setPlace] = useState<Hook | null>(before?.hook ?? null);
  const [problem, setProblem] = useState("");
  const rack = racks.find(({ id }) => id === (place?.rack ?? racks[0]?.id));
  if (!rack) {
    return <p className="text-soft">Add a rack first.</p>;
  }
  const chosen = { rack: rack.id, row: place?.row ?? 1, column: place?.column ?? 1 };
  const isInside = chosen.row <= rack.rows && chosen.column <= rack.columns;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (isInside) {
      onHang(held, chosen);
    } else {
      setProblem("This rack isn't that large.");
    }
  }
  const choice = (name: "row" | "column", label: string, last: number) => (
    <Field label={label}>
      {(control) => (
        <Select
          {...control}
          value={chosen[name]}
          onChange={(event) => setPlace({ ...chosen, [name]: Number(event.target.value) })}
        >
          {upTo(Math.max(last, chosen[name])).map((number) => (
            <option key={number}>{number}</option>
          ))}
        </Select>
      )}
    </Field>
  );
  return (
    <form onSubmit={submit} className="flex flex-col gap-3">
      <p className="text-soft">
        {held.name}. {before ? `It hung on ${placeText(before.rack, before.hook)}.` : ""} Click on a
        hook, or say which one:
      </p>
      <Field label="Rack">
        {(control) => (
          <Select
            {...control}
            value={rack.id}
            onChange={(event) => setPlace({ ...chosen, rack: Number(event.target.value) })}
          >
            {racks.map(({ id, name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <div className="grid grid-cols-2 gap-3">
        {choice("row", "Row", rack.rows)}
        {choice("column", "Hook", rack.columns)}
      </div>
      <FormError>{problem}</FormError>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" look="main">
          Hang it there
        </Button>
        <Button onClick={() => onHold(null)}>{before ? "Put it back" : "Never mind"}</Button>
        {before && (
          <Button look="quiet" onClick={() => onHang(held, null)}>
            It has no place
          </Button>
        )}
      </div>
    </form>
  );
}
