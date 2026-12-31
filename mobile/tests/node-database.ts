import { DatabaseSync } from "node:sqlite";
import type { Database } from "@/offline/sqlite-store";

/** Node's SQLite with expo-sqlite's functions, so the tests run the app's real SQL. */
export function nodeDatabase(path = ":memory:"): Database {
  const db = new DatabaseSync(path);
  return {
    execAsync: async (sql) => db.exec(sql),
    runAsync: async (sql, params) => {
      const { changes } = db.prepare(sql).run(...params);
      return { changes: Number(changes) };
    },
    getAllAsync: async <Row>(sql: string, params: string[]) =>
      db.prepare(sql).all(...params) as Row[],
    withTransactionAsync: async (task) => {
      db.exec("BEGIN");
      try {
        await task();
        db.exec("COMMIT");
      } catch (error) {
        db.exec("ROLLBACK");
        throw error;
      }
    },
  };
}
