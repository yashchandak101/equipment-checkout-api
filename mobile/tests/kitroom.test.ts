import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Session } from "@/api/session";
import { ownerNameOf } from "@/api/session";
import { type Kitroom, openKitroom } from "@/kitroom";
import { oneAtATime } from "@/offline/one-at-a-time";
import { openStore } from "@/offline/sqlite-store";
import type { Store } from "@/offline/store";
import { FakeServer } from "./fake-server";
import { nodeDatabase } from "./node-database";
import { board, item } from "./things";

const session: Session = {
  server: "https://api.kitroom.example",
  person: { employee_code: "E-01", full_name: "Asha Mehta", permissions: [] },
  company: {
    name: "Northlight Studios",
    slug: "northlight",
    timezone: "Asia/Kolkata",
    items_per_person: 5,
    longest_loan_days: 30,
    monthly_report: false,
    predicts_late: false,
    uses_assistant: false,
    demo_ends_at: null,
  },
};

let store: Store;
let server: FakeServer;
let kitroom: Kitroom;
let keptPhotos: string[] = [];
const onSignedOut = vi.fn();
let last = 0;

const open = () =>
  openKitroom({
    session,
    store,
    server,
    photos: {
      keep: async ({ uri }) => uri,
      address: (name) => name,
      size: () => 1,
      put: async () => 200,
      tidy: (names) => {
        keptPhotos = names;
      },
    },
    newId: () => `id-${++last}`,
    onSignedOut,
  });

beforeEach(async () => {
  vi.useFakeTimers();
  store = await openStore(nodeDatabase());
  server = new FakeServer();
  kitroom = await open();
  await kitroom.sync();
});
afterEach(async () => {
  await kitroom.close({ erase: false });
  vi.useRealTimers();
});

const first = () => {
  const [found] = kitroom.snapshot().items;
  if (!found) {
    throw new Error("There are no items.");
  }
  return found;
};
const dueAt = "2026-06-11T12:30:00Z";
const details = { photos: [], note: "", needsRepair: false };

describe("a phone without internet", () => {
  beforeEach(() => {
    server.isReachable = false;
  });

  it("shows what you did right away, also after a restart", async () => {
    await kitroom.take(first(), { dueAt, photos: [] });
    expect(first()).toMatchObject({ status: "CHECKED_OUT", is_mine: true });

    await kitroom.close({ erase: false });
    kitroom = await open();
    expect(first()).toMatchObject({ status: "CHECKED_OUT", is_mine: true });
    expect(kitroom.snapshot().changes).toHaveLength(1);
  });

  it("sends a whole visit to the storeroom once it's back", async () => {
    await kitroom.take(first(), { dueAt, photos: [] });
    await kitroom.giveBack(first(), { ...details, note: "Scratched", photos: ["scratch.jpg"] });
    await kitroom.sync();
    expect(kitroom.snapshot().connection).toBe("none");
    expect(keptPhotos).toEqual(["scratch.jpg"]);

    server.isReachable = true;
    // Nobody touches the phone. It tries again on its own.
    await vi.advanceTimersByTimeAsync(20_000);
    expect(server.received.map(({ kind }) => kind)).toEqual(["take", "return"]);
    expect(server.received[1]).toMatchObject({ checkOutId: 101, note: "Scratched" });
    expect(kitroom.snapshot()).toMatchObject({ connection: "good", changes: [] });
    expect(keptPhotos).toEqual([]);
  });

  it("forgets a check-out together with its return", async () => {
    await kitroom.take(first(), { dueAt, photos: [] });
    await kitroom.giveBack(first(), details);
    const [taken] = kitroom.snapshot().changes;
    await kitroom.drop(taken as NonNullable<typeof taken>);
    expect(kitroom.snapshot().changes).toEqual([]);
    expect(first().status).toBe("AVAILABLE");
  });

  it("knows the items it has seen before, but can't look up a new label", async () => {
    expect(await kitroom.find("7K3M9QX2TB")).toMatchObject({ name: "Sony FX3" });
    expect(await kitroom.find("NEWNEWNEW2")).toBe("later");
  });
});

it("keeps a photo whose return isn't finished yet", async () => {
  await kitroom.photos.keep({ uri: "draft.jpg", width: 1, height: 1 });
  await kitroom.sync();
  expect(keptPhotos).toEqual(["draft.jpg"]);
});

it("returns what someone took on another device", async () => {
  server.current = board([item({ status: "CHECKED_OUT", checkout_id: 7, is_mine: true })]);
  await kitroom.sync();
  await kitroom.giveBack(first(), { ...details, needsRepair: true });
  expect(first().status).toBe("MAINTENANCE");
  await kitroom.sync();
  expect(server.received).toMatchObject([{ kind: "return", checkOutId: 7, needsRepair: true }]);
});

it("looks up a label that's newer than its list of items", async () => {
  server.labels.set("NEWNEWNEW2", item({ id: 2, name: "New drone", label_code: "NEWNEWNEW2" }));
  expect(await kitroom.find("NEWNEWNEW2")).toMatchObject({ name: "New drone" });
  expect(kitroom.snapshot().items).toHaveLength(2);
  expect(await kitroom.find("NOTALABEL2")).toBe("unknown");
});

it("says so when the session has ended, and keeps what's waiting", async () => {
  server.rule = () => ({ kind: "signed-out" });
  await kitroom.take(first(), { dueAt, photos: [] });
  await kitroom.sync();
  expect(onSignedOut).toHaveBeenCalled();
  expect(await store.changes()).toHaveLength(1);
});

it("keeps what people do on a shared phone apart", () => {
  const someoneElse = { ...session, person: { ...session.person, employee_code: "E-02" } };
  expect(ownerNameOf(session)).toBe("api-kitroom-example--northlight--e-01");
  expect(ownerNameOf(someoneElse)).not.toBe(ownerNameOf(session));
});

it("runs once more when it was asked during a run, and never twice at the same time", async () => {
  vi.useRealTimers();
  let [running, most, runs] = [0, 0, 0];
  const run = oneAtATime(async () => {
    running += 1;
    most = Math.max(most, running);
    await new Promise((resolve) => setTimeout(resolve, 5));
    running -= 1;
    runs += 1;
  });
  await Promise.all([run(), run(), run()]);
  expect([most, runs]).toEqual([1, 2]);
  await run();
  expect(runs).toBe(3);
});
