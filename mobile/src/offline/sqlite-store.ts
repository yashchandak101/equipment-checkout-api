import type { Change } from "./changes";
import type { SavedBoard, Store } from "./store";

/** The part of expo-sqlite that this needs. The tests pass in Node's own SQLite. */
export type Database = {
  execAsync(sql: string): Promise<void>;
  runAsync(sql: string, params: string[]): Promise<{ changes: number }>;
  getAllAsync<Row>(sql: string, params: string[]): Promise<Row[]>;
  withTransactionAsync(task: () => Promise<void>): Promise<void>;
};

/**
 * Each step moves the tables from one version to the next. A phone can skip many versions of the
 * app, so steps are only ever added.
 */
const STEPS = [
  `CREATE TABLE changes (
     position INTEGER PRIMARY KEY AUTOINCREMENT,
     id TEXT NOT NULL UNIQUE,
     content TEXT NOT NULL
   );
   CREATE TABLE facts (name TEXT PRIMARY KEY, content TEXT NOT NULL);`,
];

export async function openStore(db: Database): Promise<Store> {
  await db.execAsync("PRAGMA journal_mode = WAL;");
  const [row] = await db.getAllAsync<{ user_version: number }>("PRAGMA user_version", []);
  const version = row?.user_version ?? 0;
  for (const [index, step] of STEPS.entries()) {
    if (index >= version) {
      await db.withTransactionAsync(async () => {
        await db.execAsync(`${step} PRAGMA user_version = ${index + 1};`);
      });
    }
  }

  const contents = async <Thing>(sql: string): Promise<Thing[]> => {
    const rows = await db.getAllAsync<{ content: string }>(sql, []);
    return rows.map(({ content }) => JSON.parse(content) as Thing);
  };

  return {
    changes: () => contents<Change>("SELECT content FROM changes ORDER BY position"),
    add: async (change) => {
      await db.runAsync("INSERT INTO changes (id, content) VALUES (?, ?)", [
        change.id,
        JSON.stringify(change),
      ]);
    },
    update: async (change) => {
      const { changes } = await db.runAsync("UPDATE changes SET content = ? WHERE id = ?", [
        JSON.stringify(change),
        change.id,
      ]);
      return changes > 0;
    },
    remove: async (id) => {
      await db.runAsync("DELETE FROM changes WHERE id = ?", [id]);
    },
    board: async () => {
      const [saved] = await contents<SavedBoard>("SELECT content FROM facts WHERE name = 'board'");
      return saved ?? null;
    },
    saveBoard: async (saved) => {
      await db.runAsync(
        `INSERT INTO facts (name, content) VALUES ('board', ?)
         ON CONFLICT (name) DO UPDATE SET content = excluded.content`,
        [JSON.stringify(saved)],
      );
    },
    erase: () => db.execAsync("DELETE FROM changes; DELETE FROM facts;"),
  };
}
