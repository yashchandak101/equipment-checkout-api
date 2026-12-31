import { afterEach, describe, expect, it, vi } from "vitest";
import { ask } from "@/api/ask";

const broken = (code: string) => new TypeError("fetch failed", { cause: { code } });
const fetches = (...results: (Error | Response)[]) => {
  const mock = vi.fn(async () => {
    const next = results.shift();
    if (next instanceof Response) {
      return next;
    }
    throw next;
  });
  vi.stubGlobal("fetch", mock);
  return mock;
};
afterEach(() => vi.unstubAllGlobals());

describe("asking the API", () => {
  it("asks once more when the connection was closed in that moment", async () => {
    const mock = fetches(broken("UND_ERR_SOCKET"), new Response("here"));
    expect(await (await ask("http://api/board")).text()).toBe("here");
    expect(mock).toHaveBeenCalledTimes(2);
  });

  it("gives up when that doesn't help", async () => {
    const mock = fetches(broken("ECONNRESET"), broken("ECONNRESET"), new Response("too late"));
    await expect(ask("http://api/board")).rejects.toThrow("fetch failed");
    expect(mock).toHaveBeenCalledTimes(2);
  });

  it("never repeats a change, because it may have gone through", async () => {
    const mock = fetches(broken("UND_ERR_SOCKET"), new Response("twice"));
    await expect(ask("http://api/checkouts", { method: "POST" })).rejects.toThrow();
    expect(mock).toHaveBeenCalledTimes(1);
  });

  it("doesn't knock again where nobody is", async () => {
    const mock = fetches(broken("ECONNREFUSED"), new Response("?"));
    await expect(ask("http://api/board")).rejects.toThrow();
    expect(mock).toHaveBeenCalledTimes(1);
  });
});
