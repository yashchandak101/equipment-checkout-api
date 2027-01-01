import { beforeEach, describe, expect, it, vi } from "vitest";
import { ask } from "@/api/answers";
import { connect, type TokenBox, type Tokens } from "@/api/client";
import { kitroomServer } from "@/api/kitroom-server";
import { giveBack, take } from "./things";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

let tokens: Tokens | null;
const box: TokenBox = {
  get: () => tokens,
  set: async (next) => {
    tokens = next;
  },
};
const requests: { path: string; key: string | null; body: unknown; token: string | null }[] = [];
let answer: (path: string, token: string | null) => Response;

beforeEach(() => {
  tokens = { access: "old", refresh: "refresh-1" };
  requests.length = 0;
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    const token = request.headers.get("Authorization");
    const body = request.method === "GET" ? null : await request.json();
    requests.push({ path, key: request.headers.get("Idempotency-Key"), body, token });
    return answer(path, token);
  });
});

const api = () => connect("https://api.kitroom.example", box);
const times = (part: string) => requests.filter(({ path }) => path.includes(part)).length;

describe("the session", () => {
  it("is renewed once, even if many requests need it at the same moment", async () => {
    answer = (path, token) => {
      if (path.includes("refresh")) {
        return json({ access: "new", refresh: "refresh-2" });
      }
      return token === "Bearer new" ? json({ items: [] }) : json({}, 401);
    };
    const client = api();
    const answers = await Promise.all([1, 2, 3].map(() => ask(client.GET("/api/v1/board/"))));
    expect(answers.map(({ kind }) => kind)).toEqual(["ok", "ok", "ok"]);
    expect(times("refresh")).toBe(1);
    expect(tokens).toEqual({ access: "new", refresh: "refresh-2" });
  });

  it("sends the same change again after renewing", async () => {
    answer = (path, token) => {
      if (path.includes("refresh")) {
        return json({ access: "new", refresh: "refresh-2" });
      }
      return token === "Bearer new" ? json({ id: 41 }, 201) : json({}, 401);
    };
    const change = take();
    const server = kitroomServer(api(), { employee_code: "E-01" }, noFiles);
    expect(await server.send(change, [])).toEqual({ kind: "done", checkOutId: 41 });
    const sent = requests.filter(({ path }) => path.includes("checkouts"));
    expect(sent.map(({ key }) => key)).toEqual([change.id, change.id]);
    expect(sent[1]?.body).toEqual(sent[0]?.body);
  });

  it("ends when the server doesn't accept it any more", async () => {
    answer = () => json({}, 401);
    expect(await ask(api().GET("/api/v1/board/"))).toMatchObject({ kind: "signed-out" });
    expect(tokens).toBeNull();
  });

  it("says when only a code is missing", async () => {
    answer = () => json({ code: "code_needed" }, 401);
    const body = { email: "asha@example.com", password: "right", code: "" };
    expect(await ask(api().POST("/api/v1/auth/token/", { body }))).toEqual({
      kind: "signed-out",
      code: "code_needed",
    });
  });

  it("doesn't end because the internet is gone while renewing", async () => {
    answer = (path) => {
      if (path.includes("refresh")) {
        throw new TypeError("Network request failed");
      }
      return json({}, 401);
    };
    expect(await ask(api().GET("/api/v1/board/"))).toEqual({ kind: "later" });
    expect(tokens).not.toBeNull();
  });
});

const noFiles = { size: () => null, put: async () => 200 };

describe("what an answer means", () => {
  it.each([
    [() => json({ id: 1 }), { kind: "ok" }],
    [() => json({ detail: "Not now.", code: "no" }, 409), { kind: "refused", problem: "Not now." }],
    [() => json({}, 429), { kind: "later" }],
    [() => json({}, 503), { kind: "later" }],
    [() => json({}, 500), { kind: "fault" }],
    [() => new Response("<h1>Welcome to our hotel</h1>"), { kind: "later" }],
  ])("%#", async (response, expected) => {
    answer = response;
    expect(await ask(api().GET("/api/v1/board/"))).toMatchObject(expected);
  });
});

it("uploads a photo in two steps, and notices when the server has lost it", async () => {
  const put = vi.fn(async () => 200);
  const server = kitroomServer(api(), { employee_code: "E-01" }, { size: () => 1234, put });
  answer = () => json({ id: "photo-1", upload_url: "https://photos.example/x" }, 201);
  expect(await server.upload("a.jpg")).toEqual({ kind: "done", id: "photo-1" });
  expect(put).toHaveBeenCalledWith("a.jpg", "https://photos.example/x", "image/jpeg");

  answer = () => json({ code: "photo_not_found", detail: "…" }, 400);
  expect(await server.send(giveBack({ checkOutId: 7 }), ["photo-1"])).toEqual({
    kind: "photos-gone",
  });
});
