import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, it } from "vitest";
import { openStore } from "@/offline/sqlite-store";
import { nodeDatabase } from "./node-database";
import { board, giveBack, item, take } from "./things";

const saved = { board: board([item()]), savedAt: "2026-06-10T10:00:00Z" };

it("still has everything after the app was closed", async () => {
  const file = join(mkdtempSync(join(tmpdir(), "kitroom-")), "kitroom.db");
  const [first, second] = [take(), giveBack({ checkOutId: 7, note: "Lens cap 'lost'" })];
  const before = await openStore(nodeDatabase(file));
  await before.add(first);
  await before.add(second);
  await before.saveBoard({ ...saved, savedAt: "2026-06-09T10:00:00Z" });
  await before.saveBoard(saved);

  const after = await openStore(nodeDatabase(file));

  expect(await after.changes()).toEqual([first, second]);
  expect(await after.board()).toEqual(saved);
});

it("keeps a change's place, and doesn't bring back one that was removed", async () => {
  const store = await openStore(nodeDatabase());
  const [first, second] = [take(), take()];
  await store.add(first);
  await store.add(second);
  expect(await store.update({ ...first, faults: 1 })).toBe(true);
  expect((await store.changes()).map(({ id }) => id)).toEqual([first.id, second.id]);

  await store.remove(first.id);
  expect(await store.update(first)).toBe(false);
  expect((await store.changes()).map(({ id }) => id)).toEqual([second.id]);
});

it("forgets everything when someone signs out", async () => {
  const store = await openStore(nodeDatabase());
  await store.add(take());
  await store.saveBoard(saved);
  await store.erase();
  expect([await store.changes(), await store.board()]).toEqual([[], null]);
});
