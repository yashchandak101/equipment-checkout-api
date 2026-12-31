import type { components } from "../api/schema";

export type Item = components["schemas"]["BoardItem"];
export type Board = components["schemas"]["Board"];

export type Photo = {
  /** A file name and not a path, because iOS moves the app's folder with every update. */
  name: string;
  /** Its ID at the server, once it's uploaded. */
  uploadedAs?: string;
};

export type Common = {
  /** Also the Idempotency-Key, so sending a change twice does it once. */
  id: string;
  itemId: number;
  tag: string;
  name: string;
  /** When someone really did it, which can be hours before it's sent. */
  happenedAt: string;
  photos: Photo[];
  state: "waiting" | "refused";
  /** Why the server refused it, in words for people. */
  problem?: string;
  /** How often the server broke on it. */
  faults?: number;
};

export type Take = Common & { kind: "take"; dueAt: string };

export type Return = Common & {
  kind: "return";
  note: string;
  needsRepair: boolean;
  /** Which check-out it ends. Unknown while that check-out is still waiting itself. */
  checkOutId?: number;
  /** Then this is the change that makes the check-out, and it has to go first. */
  after?: string;
};

export type Change = Take | Return;

/**
 * The items as this phone's owner knows them: what the server said last, plus what they've done
 * since. Without this, a camera they just took would still say "here" until there's internet.
 */
export function withChanges(items: Item[], changes: Change[]): Item[] {
  const waiting = changes.filter(({ state }) => state === "waiting");
  if (waiting.length === 0) {
    return items;
  }
  return items.map((item) =>
    waiting.filter(({ itemId }) => itemId === item.id).reduce(applied, item),
  );
}

/** The items once the server has accepted a change. */
export function withDone(items: Item[], change: Change, checkOutId: number): Item[] {
  return items.map((item) => {
    if (item.id !== change.itemId) {
      return item;
    }
    const done = applied(item, change);
    return change.kind === "take" ? { ...done, checkout_id: checkOutId } : done;
  });
}

function applied(item: Item, change: Change): Item {
  if (change.kind === "take") {
    return {
      ...item,
      status: "CHECKED_OUT",
      is_mine: true,
      is_rented: false,
      holder: null,
      checkout_id: null,
      due_at: change.dueAt,
    };
  }
  return {
    ...item,
    status: change.needsRepair ? "MAINTENANCE" : "AVAILABLE",
    is_mine: false,
    is_rented: false,
    holder: null,
    checkout_id: null,
    due_at: null,
  };
}

/** The waiting check-out of this item, if it was taken on this phone and not sent yet. */
export function unsentTakeOf(itemId: number, changes: Change[]): Take | undefined {
  return changes.findLast(
    (change): change is Take =>
      change.kind === "take" && change.itemId === itemId && change.state === "waiting",
  );
}

/** A change and everything that can't happen without it. */
export function withDependents(id: string, changes: Change[]): Change[] {
  return changes.filter(
    (change) => change.id === id || (change.kind === "return" && change.after === id),
  );
}
