"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Checkbox, FormError, Input } from "@/components/ui/field";

type Product = Schemas["Product"];

export function ItemsDialog({
  product,
  onClose,
}: {
  product: Product | null;
  onClose: () => void;
}) {
  return (
    <Dialog
      open={product !== null}
      onOpenChange={(open) => !open && onClose()}
      title={product ? `Items of ${product.name}` : "Items"}
      description="Customers get any of these, so they have to be the same."
    >
      {product && <ItemsForm product={product} onClose={onClose} />}
    </Dialog>
  );
}

function ItemsForm({ product, onClose }: { product: Product; onClose: () => void }) {
  const { data: board } = useQuery(queries.board());
  const [chosen, setChosen] = useState(new Set(product.items));
  const [search, setSearch] = useState("");
  const save = useChange({
    run: (asset_tags: string[]) =>
      unwrap(
        api.PUT("/api/v1/products/{id}/items/", {
          params: { path: { id: product.id } },
          body: { asset_tags },
        }),
      ),
    success: ({ name, items }) => `${name} has ${items.length} items now.`,
    onDone: onClose,
  });

  const words = search.trim().toLowerCase();
  const sameCategory = (board?.items ?? []).filter(({ category }) => category === product.category);
  // What belongs to it already comes first, and stays there while someone changes it.
  const belongs = new Set(product.items);
  const shown = [
    ...sameCategory.filter(({ asset_tag }) => belongs.has(asset_tag)),
    ...sameCategory.filter(({ asset_tag }) => !belongs.has(asset_tag)),
  ].filter(
    ({ name, asset_tag }) =>
      chosen.has(asset_tag) || `${name} ${asset_tag}`.toLowerCase().includes(words),
  );
  const toggle = (tag: string) => {
    const next = new Set(chosen);
    if (!next.delete(tag)) {
      next.add(tag);
    }
    setChosen(next);
  };

  return (
    <div className="flex flex-col gap-4">
      <Input
        type="search"
        aria-label="Search items"
        placeholder="Name or tag"
        value={search}
        onChange={(event) => setSearch(event.target.value)}
      />
      <ul className="max-h-72 overflow-y-auto border-y border-rule">
        {shown.map(({ asset_tag, name }) => (
          <li key={asset_tag} className="border-t border-rule py-2 first:border-t-0">
            <Checkbox
              checked={chosen.has(asset_tag)}
              onChange={() => toggle(asset_tag)}
              label={
                <>
                  <span className="tag-text">{asset_tag}</span> {name}
                </>
              }
            />
          </li>
        ))}
        {shown.length === 0 && <li className="py-4 text-soft">Nothing matches.</li>}
      </ul>
      <FormError>{save.isError && messageOf(save.error)}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Cancel</Button>
        <Button look="main" busy={save.isPending} onClick={() => save.mutate([...chosen])}>
          Save
        </Button>
      </DialogButtons>
    </div>
  );
}
