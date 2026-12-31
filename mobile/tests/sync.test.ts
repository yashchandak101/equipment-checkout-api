import { beforeEach, describe, expect, it } from "vitest";
import type { Change } from "@/offline/changes";
import { openStore } from "@/offline/sqlite-store";
import type { Store } from "@/offline/store";
import { sync } from "@/offline/sync";
import { FakeServer } from "./fake-server";
import { nodeDatabase } from "./node-database";
import { board, giveBack, item, take } from "./things";

let store: Store;
let server: FakeServer;

beforeEach(async () => {
  store = await openStore(nodeDatabase());
  server = new FakeServer();
});

const add = async (...changes: Change[]) => {
  for (const change of changes) {
    await store.add(change);
  }
};

describe("sending what happened offline", () => {
  it("keeps everything until there's internet, and then sends it in order", async () => {
    const [first, second, third] = [take({ itemId: 1 }), take({ itemId: 2 }), take({ itemId: 3 })];
    await add(first, second, third);
    server.isReachable = false;
    expect(await sync(store, server)).toBe("later");
    expect(await store.changes()).toHaveLength(3);

    server.isReachable = true;
    expect(await sync(store, server)).toBe("up-to-date");
    expect(server.received.map(({ id }) => id)).toEqual([first.id, second.id, third.id]);
    expect(await store.changes()).toEqual([]);
    expect((await store.board())?.board).toEqual(board([item()]));
  });

  it("does something once, even when the answer gets lost", async () => {
    await add(take());
    server.losesNextAnswer = true;
    expect(await sync(store, server)).toBe("later");
    expect(await sync(store, server)).toBe("up-to-date");
    expect(server.received).toHaveLength(1);
  });

  it("returns something that was also taken offline", async () => {
    const taken = take();
    await add(taken, giveBack({ after: taken.id }));
    server.losesNextAnswer = true;

    await sync(store, server);
    await sync(store, server);

    const [, returned] = server.received;
    expect(returned).toMatchObject({ kind: "return", checkOutId: 101 });
    expect(returned).not.toHaveProperty("after");
  });

  it("still knows what it sent when the connection goes right after", async () => {
    await sync(store, server);
    await add(take());
    server.board = async () => ({ kind: "later" });
    expect(await sync(store, server)).toBe("later");
    expect(await store.changes()).toEqual([]);
    expect((await store.board())?.board.items).toMatchObject([
      { status: "CHECKED_OUT", is_mine: true, checkout_id: 101 },
    ]);
  });

  it("doesn't bring back a change that was removed while it was being sent", async () => {
    const change = take({ photos: [{ name: "a.jpg" }] });
    await add(change);
    const upload = server.upload.bind(server);
    server.upload = async (name) => {
      await store.remove(change.id);
      return upload(name);
    };
    expect(await sync(store, server)).toBe("up-to-date");
    expect(server.received).toEqual([]);
    expect(await store.changes()).toEqual([]);
  });
});

describe("photos", () => {
  const sentPhotos = () =>
    server.received[0]?.photos.map(({ uploadedAs }) => uploadedAs) ?? "nothing arrived";

  it("go first, and only once", async () => {
    await add(giveBack({ checkOutId: 7, photos: [{ name: "a.jpg" }, { name: "b.jpg" }] }));
    server.losesNextAnswer = true;
    await sync(store, server);
    await sync(store, server);
    expect(server.uploads).toEqual(["a.jpg", "b.jpg"]);
    expect(sentPhotos()).toEqual(["a.jpg (1)", "b.jpg (2)"]);
  });

  it("are sent again if the server deleted them in the meantime", async () => {
    await add(giveBack({ checkOutId: 7, photos: [{ name: "a.jpg", uploadedAs: "an old ID" }] }));
    server.rule = ({ photos: [photo] }) =>
      photo?.uploadedAs === "an old ID" ? { kind: "photos-gone" } : { kind: "ok" };
    expect(await sync(store, server)).toBe("later");
    expect(await sync(store, server)).toBe("up-to-date");
    expect(sentPhotos()).toEqual(["a.jpg (1)"]);
  });

  it("don't stop a return when a file is lost", async () => {
    await add(giveBack({ checkOutId: 7, photos: [{ name: "lost.jpg" }, { name: "b.jpg" }] }));
    server.filesGone.add("lost.jpg");
    expect(await sync(store, server)).toBe("up-to-date");
    expect(sentPhotos()).toEqual(["b.jpg (1)"]);
  });
});

describe("when the server says no", () => {
  const isTaken = { kind: "refused", problem: "This item isn't available right now." } as const;

  it("keeps the change to show it, and carries on with the rest", async () => {
    await add(take({ itemId: 1 }), take({ itemId: 2 }));
    server.rule = ({ itemId }) => (itemId === 1 ? isTaken : { kind: "ok" });

    expect(await sync(store, server)).toBe("up-to-date");

    expect(server.received).toHaveLength(1);
    expect(await store.changes()).toMatchObject([
      { itemId: 1, state: "refused", problem: isTaken.problem },
    ]);
  });

  it("doesn't return what was never taken", async () => {
    const taken = take();
    await add(taken, giveBack({ after: taken.id }));
    server.rule = () => isTaken;

    await sync(store, server);

    expect(server.received).toEqual([]);
    expect((await store.changes()).map(({ state }) => state)).toEqual(["refused", "refused"]);
  });

  it("stops when the session has ended, and loses nothing", async () => {
    await add(take(), take({ itemId: 2 }));
    server.rule = () => ({ kind: "signed-out" });
    expect(await sync(store, server)).toBe("signed-out");
    expect(await store.changes()).toHaveLength(2);
  });

  it("puts a change aside that breaks the server every time", async () => {
    await add(take({ itemId: 1 }), take({ itemId: 2 }));
    server.rule = ({ itemId }) => ({ kind: itemId === 1 ? "fault" : "ok" });

    const results: string[] = [];
    for (let run = 0; run < 8; run++) {
      results.push(await sync(store, server));
    }

    expect(results).toEqual([...Array(7).fill("later"), "up-to-date"]);
    expect(server.received.map(({ itemId }) => itemId)).toEqual([2]);
  });
});
