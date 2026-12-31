import type { Board, Change, Item } from "@/offline/changes";
import type { NotDone, Sent, Server, Uploaded } from "@/offline/sync";
import { board, item } from "./things";

type Answer = { kind: "ok" } | { kind: "photos-gone" } | NotDone;

/** Behaves like the real API: the same key gets the same answer, and nothing happens twice. */
export class FakeServer implements Server {
  isReachable = true;
  /** Accepts the next request, but the answer gets lost on the way back. */
  losesNextAnswer = false;
  /** Decides about each new change. */
  rule: (change: Change) => Answer = () => ({ kind: "ok" });
  received: Change[] = [];
  uploads: string[] = [];
  filesGone = new Set<string>();
  current: Board = board([item()]);
  labels = new Map<string, Item>();
  private answers = new Map<string, Sent>();

  async send(change: Change): Promise<Sent> {
    if (!this.isReachable) {
      return { kind: "later" };
    }
    let answer = this.answers.get(change.id);
    if (!answer) {
      const decision = this.rule(change);
      if (decision.kind !== "ok") {
        return decision;
      }
      this.received.push(change);
      answer = { kind: "done", checkOutId: 100 + this.received.length };
      this.answers.set(change.id, answer);
    }
    if (this.losesNextAnswer) {
      this.losesNextAnswer = false;
      return { kind: "later" };
    }
    return answer;
  }

  async upload(name: string): Promise<Uploaded> {
    if (this.filesGone.has(name)) {
      return { kind: "file-gone" };
    }
    if (!this.isReachable) {
      return { kind: "later" };
    }
    this.uploads.push(name);
    return { kind: "done", id: `${name} (${this.uploads.length})` };
  }

  async board(): Promise<{ kind: "done"; board: Board } | NotDone> {
    return this.isReachable ? { kind: "done", board: this.current } : { kind: "later" };
  }

  async find(code: string): Promise<Item | "unknown" | "later"> {
    return this.isReachable ? (this.labels.get(code) ?? "unknown") : "later";
  }
}
