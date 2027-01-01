import type { NotDone } from "../offline/sync";
import type { components } from "./schema";

type Problem = Partial<components["schemas"]["Problem"]>;
type Reply = { data?: unknown; error?: unknown; response: Response };

export type Answer<Data> = { kind: "ok"; data: Data } | (NotDone & { code?: string });

const COME_BACK_LATER = new Set([408, 425, 429, 502, 503, 504]);

/** Sorts everything that can come back from a request, or not come back, into what to do next. */
export async function ask<R extends Reply>(
  request: Promise<R>,
): Promise<Answer<NonNullable<R["data"]>>> {
  let reply: R;
  try {
    reply = await request;
  } catch {
    return { kind: "later" };
  }
  const { status, ok } = reply.response;
  if (ok) {
    // The Wi-Fi of a hotel answers every request with "200" and its own sign-in page.
    const isOurs = typeof reply.data === "object" && reply.data !== null;
    return isOurs ? { kind: "ok", data: reply.data as NonNullable<R["data"]> } : { kind: "later" };
  }
  const problem: Problem = typeof reply.error === "object" && reply.error ? reply.error : {};
  if (status === 401) {
    return { kind: "signed-out", code: problem.code };
  }
  if (COME_BACK_LATER.has(status)) {
    return { kind: "later" };
  }
  if (status >= 500) {
    return { kind: "fault" };
  }
  return {
    kind: "refused",
    problem: problem.detail ?? "The server didn't accept this.",
    code: problem.code,
  };
}
