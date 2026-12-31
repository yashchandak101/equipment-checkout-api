import type { Board, Change } from "./changes";

export type SavedBoard = { board: Board; savedAt: string };

/** What stays on the phone when the app is closed. Everyone who signs in gets their own. */
export type Store = {
  /** In the order in which they were made. */
  changes(): Promise<Change[]>;
  add(change: Change): Promise<void>;
  /** False if it isn't there any more, because someone removed it in the meantime. */
  update(change: Change): Promise<boolean>;
  remove(id: string): Promise<void>;
  /** The items, as the server last described them. */
  board(): Promise<SavedBoard | null>;
  saveBoard(saved: SavedBoard): Promise<void>;
  /** Erases everything, for someone who signs out. */
  erase(): Promise<void>;
};
