import type { PhotoFiles } from "./api/kitroom-server";
import type { components } from "./api/schema";
import type { Session } from "./api/session";
import {
  type Change,
  type Item,
  unsentTakeOf,
  withChanges,
  withDependents,
} from "./offline/changes";
import { oneAtATime } from "./offline/one-at-a-time";
import type { SavedBoard, Store } from "./offline/store";
import { type Server, sync } from "./offline/sync";
import type { Picture } from "./phone/picture";

export type Snapshot = {
  /** With what this phone did, even if the server doesn't know about it yet. */
  items: Item[];
  /** What each category looks like on the wall. */
  shapes: Record<string, components["schemas"]["Shape"]>;
  /** Null until the items were loaded once. */
  updatedAt: string | null;
  changes: Change[];
  connection: "busy" | "good" | "none";
};

/** Photos that wait on this phone until they're sent. */
export type PhotoStore = PhotoFiles & {
  /** Makes a picture smaller and keeps it. Gives back its name. */
  keep(picture: Picture): Promise<string>;
  /** For showing it. */
  address(name: string): string;
  /** Deletes all others. */
  tidy(needed: string[]): void;
};

export type Parts = {
  session: Session;
  store: Store;
  server: Server & { find(labelCode: string): Promise<Item | "unknown" | "later"> };
  photos: PhotoStore;
  newId(): string;
  onSignedOut(): void;
};

type Extra = { photos: string[] };

const TRY_AGAIN_AFTER = [5, 20, 60, 300].map((seconds) => seconds * 1000);

/**
 * Everything the app knows and does, without any screens.
 *
 * Whatever you do is saved on the phone first, and that's when it's done as far as you're
 * concerned. Telling the server is a separate job that can happen a second or two days later.
 */
export async function openKitroom(parts: Parts) {
  const { session, store, server, photos } = parts;
  const listeners = new Set<() => void>();
  let saved: SavedBoard | null = await store.board();
  let snapshot = describe(saved, await store.changes(), "busy");
  let timer: ReturnType<typeof setTimeout> | undefined;
  let failures = 0;
  let isClosed = false;

  const show = async (connection = snapshot.connection) => {
    snapshot = describe(saved, await store.changes(), connection);
    for (const listener of listeners) {
      listener();
    }
  };

  const syncNow = oneAtATime(async () => {
    clearTimeout(timer);
    if (isClosed) {
      return;
    }
    await show("busy");
    const result = await sync(store, server);
    saved = await store.board();
    if (result === "later" && !isClosed) {
      const wait = TRY_AGAIN_AFTER[Math.min(failures, TRY_AGAIN_AFTER.length - 1)];
      timer = setTimeout(syncNow, wait);
      failures += 1;
    } else {
      failures = 0;
    }
    await show(result === "up-to-date" ? "good" : "none");
    tidyPhotos();
    if (result === "signed-out") {
      parts.onSignedOut();
    }
  });

  /** The names of photos that someone took, but whose change isn't recorded yet. */
  const drafts = new Set<string>();
  const tidyPhotos = () => {
    const waiting = snapshot.changes.flatMap((change) => change.photos.map(({ name }) => name));
    photos.tidy([...waiting, ...drafts]);
  };

  const record = async (change: Change) => {
    await store.add(change);
    for (const { name } of change.photos) {
      drafts.delete(name);
    }
    await show();
    // Nobody waits for this. The change is safe already.
    void syncNow();
  };
  const common = (item: Item, { photos }: Extra) => ({
    id: parts.newId(),
    itemId: item.id,
    tag: item.asset_tag,
    name: item.name,
    happenedAt: new Date().toISOString(),
    photos: photos.map((name) => ({ name })),
    state: "waiting" as const,
  });

  return {
    session,
    snapshot: () => snapshot,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    sync: syncNow,

    photos: {
      address: photos.address,
      async keep(picture: Picture): Promise<string> {
        const name = await photos.keep(picture);
        drafts.add(name);
        return name;
      },
    },

    /** The item that a label belongs to. */
    async find(labelCode: string): Promise<Item | "unknown" | "later"> {
      const known = snapshot.items.find(({ label_code }) => label_code === labelCode);
      if (known) {
        return known;
      }
      const found = await server.find(labelCode);
      if (typeof found === "object" && saved) {
        const board = { ...saved.board, items: [...saved.board.items, found] };
        saved = { ...saved, board };
        await store.saveBoard(saved);
        await show();
      }
      return found;
    },

    take: (item: Item, { dueAt, ...extra }: Extra & { dueAt: string }) =>
      record({ ...common(item, extra), kind: "take", dueAt }),

    giveBack(item: Item, details: Extra & { note: string; needsRepair: boolean }) {
      const { note, needsRepair, ...extra } = details;
      const change = { ...common(item, extra), kind: "return" as const, note, needsRepair };
      const unsent = unsentTakeOf(item.id, snapshot.changes);
      if (unsent) {
        return record({ ...change, after: unsent.id });
      }
      if (item.checkout_id === null) {
        throw new Error("Nobody has this item.");
      }
      return record({ ...change, checkOutId: item.checkout_id });
    },

    /** Forgets a change that wasn't sent, together with what depends on it. */
    async drop(change: Change) {
      for (const { id } of withDependents(change.id, snapshot.changes)) {
        await store.remove(id);
      }
      await show();
    },

    async close({ erase }: { erase: boolean }) {
      isClosed = true;
      clearTimeout(timer);
      if (erase) {
        await store.erase();
        photos.tidy([]);
      }
    },
  };
}

export type Kitroom = Awaited<ReturnType<typeof openKitroom>>;

function describe(
  saved: SavedBoard | null,
  changes: Change[],
  connection: Snapshot["connection"],
): Snapshot {
  return {
    items: withChanges(saved?.board.items ?? [], changes),
    shapes: Object.fromEntries(
      saved?.board.categories.map(({ slug, shape }) => [slug, shape]) ?? [],
    ),
    updatedAt: saved?.savedAt ?? null,
    changes,
    connection,
  };
}
