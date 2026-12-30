"use client";

import { Combobox } from "@base-ui/react/combobox";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type ReactNode, useDeferredValue, useState } from "react";
import { cx } from "@/lib/cx";
import { controlClass } from "./field";
import { Check, Chevron } from "./icons";

type Props<Item> = {
  value: Item | null;
  onChange: (value: Item | null) => void;
  /** Finds the items that match what was typed. An empty text finds the first few. */
  search: (text: string) => { queryKey: readonly unknown[]; queryFn: () => Promise<Item[]> };
  labelOf: (item: Item) => string;
  keyOf: (item: Item) => string | number;
  row: (item: Item) => ReactNode;
  placeholder: string;
  nothingFound: string;
  control: { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean };
};

/** A field that searches on the server while you type, for lists too long to load at once. */
export function Picker<Item>(props: Props<Item>) {
  const { value, onChange, labelOf, keyOf, row } = props;
  const [text, setText] = useState(value ? labelOf(value) : "");
  // Right after a choice the field holds its label. That's not a search.
  const typed = value && text === labelOf(value) ? "" : text.trim();
  const searched = useDeferredValue(typed);
  const found = useQuery({ ...props.search(searched), placeholderData: keepPreviousData });
  const items = found.data ?? [];

  return (
    <Combobox.Root
      items={items}
      filter={null}
      value={value}
      onValueChange={(next) => onChange(next as Item | null)}
      inputValue={text}
      onInputValueChange={setText}
      itemToStringLabel={(item) => labelOf(item as Item)}
      isItemEqualToValue={(a, b) => keyOf(a as Item) === keyOf(b as Item)}
      autoHighlight
    >
      <Combobox.InputGroup className="relative">
        <Combobox.Input
          {...props.control}
          placeholder={props.placeholder}
          className={cx(controlClass, "pr-10")}
        />
        <Combobox.Trigger
          aria-label="Show choices"
          className="absolute inset-y-0 right-0 grid w-10 cursor-pointer place-items-center text-soft"
        >
          <Chevron />
        </Combobox.Trigger>
      </Combobox.InputGroup>
      <Combobox.Portal>
        <Combobox.Positioner sideOffset={4} className="z-60 outline-none">
          <Combobox.Popup className="max-h-[min(18rem,var(--available-height))] w-(--anchor-width) overflow-y-auto overscroll-contain rounded-md bg-paper py-1 shadow-[0_6px_24px_-6px_rgb(9_38_35/45%)] ring-1 ring-[#9fb2ac]">
            <Combobox.Status className="px-3 text-xs text-soft">
              {found.isError && <span className="block py-2">The search failed. Try again.</span>}
              {found.isPending && <span className="block py-2">Searching</span>}
            </Combobox.Status>
            <Combobox.Empty>
              {found.isSuccess && (
                <span className="block px-3 py-2 text-xs text-soft">{props.nothingFound}</span>
              )}
            </Combobox.Empty>
            <Combobox.List>
              {(item: Item) => (
                <Combobox.Item
                  key={keyOf(item)}
                  value={item}
                  className="flex cursor-pointer items-center gap-2 px-3 py-2 outline-none select-none data-highlighted:bg-bench"
                >
                  <span className="min-w-0 grow">{row(item)}</span>
                  <Combobox.ItemIndicator>
                    <Check />
                  </Combobox.ItemIndicator>
                </Combobox.Item>
              )}
            </Combobox.List>
          </Combobox.Popup>
        </Combobox.Positioner>
      </Combobox.Portal>
    </Combobox.Root>
  );
}
