import { type Board, type Change, type Common, type Return, withDone } from "./changes";
import type { Store } from "./store";

/** Why something wasn't done, as far as the queue cares. */
export type NotDone =
  /** The server understood it and said no. Sending it again won't help. */
  | { kind: "refused"; problem: string }
  /** No internet, or a server that's busy. It keeps its place in the queue. */
  | { kind: "later" }
  /** The server broke on it. Worth trying again, but not forever. */
  | { kind: "fault" }
  | { kind: "signed-out" };

export type Sent = { kind: "done"; checkOutId: number } | { kind: "photos-gone" } | NotDone;
export type Uploaded = { kind: "done"; id: string } | { kind: "file-gone" } | NotDone;

export type Server = {
  send(change: Change, photoIds: string[]): Promise<Sent>;
  upload(photoName: string): Promise<Uploaded>;
  board(): Promise<{ kind: "done"; board: Board } | NotDone>;
};

export type Result = "up-to-date" | "later" | "signed-out";

const MOST_FAULTS = 8;

/**
 * Sends what's waiting, one change after the other, in the order in which people made them.
 *
 * Everything is saved after every step. The phone can lose its connection, its battery or this
 * app at any moment, and the next run carries on from there.
 */
export async function sync(store: Store, server: Server, now = () => new Date()): Promise<Result> {
  // Changes can be added while this runs, so it always asks the store what's next.
  for (;;) {
    const next = (await store.changes()).find(({ state }) => state === "waiting");
    if (!next) {
      break;
    }
    const outcome = await deliver(next, store, server);
    if (outcome === "signed-out") {
      return "signed-out";
    }
    if (outcome === "later" || outcome === "fault") {
      return "later";
    }
  }
  const answer = await server.board();
  if (answer.kind !== "done") {
    return answer.kind === "signed-out" ? "signed-out" : "later";
  }
  await store.saveBoard({ board: answer.board, savedAt: now().toISOString() });
  return "up-to-date";
}

type Delivery = "done" | "refused" | "removed" | "later" | "fault" | "signed-out";

async function deliver(original: Change, store: Store, server: Server): Promise<Delivery> {
  let change = original;
  const update = (values: Partial<Common>) => {
    change = { ...change, ...values };
    return store.update(change);
  };
  const failed = async ({ kind }: NotDone): Promise<Delivery> => {
    if (kind !== "fault") {
      return kind;
    }
    const faults = (change.faults ?? 0) + 1;
    if (faults < MOST_FAULTS) {
      await update({ faults });
      return "fault";
    }
    // One change that always breaks the server mustn't hold up everything behind it.
    await refuse(change, "The server keeps failing on this. Please show it to a manager.", store);
    return "refused";
  };

  for (const photo of original.photos) {
    if (photo.uploadedAs) {
      continue;
    }
    const upload = await server.upload(photo.name);
    if (upload.kind !== "done" && upload.kind !== "file-gone" && upload.kind !== "refused") {
      return failed(upload);
    }
    // A photo that can't be sent mustn't stop the return that it belongs to.
    const photos = change.photos.flatMap((other) => {
      if (other.name !== photo.name) {
        return [other];
      }
      return upload.kind === "done" ? [{ name: photo.name, uploadedAs: upload.id }] : [];
    });
    if (!(await update({ photos }))) {
      return "removed";
    }
  }

  const sent = await server.send(
    change,
    change.photos.flatMap(({ uploadedAs }) => uploadedAs ?? []),
  );
  if (sent.kind === "photos-gone") {
    // The server deletes photos that weren't used within a day. This phone still has them.
    await update({ photos: change.photos.map(({ name }) => ({ name })) });
    return failed({ kind: "fault" });
  }
  if (sent.kind === "refused") {
    await refuse(change, sent.problem, store);
    return "refused";
  }
  if (sent.kind !== "done") {
    return failed(sent);
  }
  // If the app dies between these steps, this change is sent again, and the server gives the
  // same answer. The first one matters when the connection goes before the items are reloaded.
  const saved = await store.board();
  if (saved) {
    const items = withDone(saved.board.items, change, sent.checkOutId);
    await store.saveBoard({ ...saved, board: { ...saved.board, items } });
  }
  for (const { after: _, ...dependent } of await dependentsOf(change, store)) {
    await store.update({ ...dependent, checkOutId: sent.checkOutId });
  }
  await store.remove(change.id);
  return "done";
}

async function refuse(change: Change, problem: string, store: Store): Promise<void> {
  await store.update({ ...change, state: "refused", problem });
  for (const dependent of await dependentsOf(change, store)) {
    const nothing = "Taking it was refused, so there's nothing to return.";
    await store.update({ ...dependent, state: "refused", problem: nothing });
  }
}

async function dependentsOf({ id }: Change, store: Store): Promise<Return[]> {
  return (await store.changes()).filter(
    (other): other is Return => other.kind === "return" && other.after === id,
  );
}
