import type { Change } from "@/offline/changes";
import type { SavedBoard, Store } from "@/offline/store";

/** The same as the SQLite store, for the version that runs in a browser. */
export async function openStoreNamed(name: string): Promise<Store> {
  const read = <Thing>(part: string, otherwise: Thing): Thing => {
    const text = localStorage.getItem(`${name}/${part}`);
    return text ? (JSON.parse(text) as Thing) : otherwise;
  };
  const write = (part: string, value: unknown) =>
    localStorage.setItem(`${name}/${part}`, JSON.stringify(value));
  const changes = () => read<Change[]>("changes", []);

  return {
    changes: async () => changes(),
    add: async (change) => write("changes", [...changes(), change]),
    update: async (change) => {
      const all = changes();
      write(
        "changes",
        all.map((other) => (other.id === change.id ? change : other)),
      );
      return all.some(({ id }) => id === change.id);
    },
    remove: async (id) =>
      write(
        "changes",
        changes().filter((change) => change.id !== id),
      ),
    board: async () => read<SavedBoard | null>("board", null),
    saveBoard: async (saved) => write("board", saved),
    erase: async () => {
      localStorage.removeItem(`${name}/changes`);
      localStorage.removeItem(`${name}/board`);
    },
  };
}
