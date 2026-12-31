import type { Board, Item, Return, Take } from "@/offline/changes";

let last = 0;
const nextId = () => `change-${++last}`;

export function item(changes: Partial<Item> = {}): Item {
  return {
    id: 1,
    asset_tag: "CAM-001",
    label_code: "7K3M9QX2TB",
    name: "Sony FX3",
    category: "cameras",
    status: "AVAILABLE",
    checkout_id: null,
    due_at: null,
    is_mine: false,
    is_rented: false,
    holder: null,
    ...changes,
  };
}

export const board = (items: Item[]): Board => ({ items, categories: [], total: items.length });

const common = {
  itemId: 1,
  tag: "CAM-001",
  name: "Sony FX3",
  happenedAt: "2026-06-10T10:00:00Z",
  state: "waiting",
} as const;

export const take = (changes: Partial<Take> = {}): Take => ({
  ...common,
  kind: "take",
  id: nextId(),
  photos: [],
  dueAt: "2026-06-11T12:30:00Z",
  ...changes,
});

export const giveBack = (changes: Partial<Return> = {}): Return => ({
  ...common,
  kind: "return",
  id: nextId(),
  photos: [],
  note: "",
  needsRepair: false,
  ...changes,
});
