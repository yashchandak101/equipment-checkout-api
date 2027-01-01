// @vitest-environment node
import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { proxy } from "@/proxy";
import { ACCESS, expiryOf, REFRESH } from "@/session/cookies";

const MINUTE = 60_000;

function tokenFor(minutes: number, name = "token"): string {
  const payload = { exp: Math.floor((Date.now() + minutes * MINUTE) / 1000), name };
  return ["header", Buffer.from(JSON.stringify(payload)).toString("base64url"), "signature"].join(
    ".",
  );
}

type Options = { access?: string; refresh?: string; method?: string; headers?: HeadersInit };

function ask(path: string, { access, refresh, method, headers }: Options = {}) {
  const request = new NextRequest(`https://kitroom.test${path}`, { method, headers });
  if (access) {
    request.cookies.set(ACCESS, access);
  }
  if (refresh) {
    request.cookies.set(REFRESH, refresh);
  }
  return proxy(request);
}

const api = vi.fn<typeof fetch>();
const isPassedOn = (response: Response) => response.headers.get("x-middleware-next") === "1";

beforeEach(() => vi.stubGlobal("fetch", api.mockReset()));
afterEach(() => vi.unstubAllGlobals());

describe("the session", () => {
  it("passes a good one on without asking the API", async () => {
    const response = await ask("/board", { access: tokenFor(10), refresh: tokenFor(1000) });
    expect(isPassedOn(response)).toBe(true);
    expect(api).not.toHaveBeenCalled();
  });

  it("gets new tokens shortly before the old one ends, for this request and the next", async () => {
    const fresh = { access: tokenFor(15, "new"), refresh: tokenFor(1000, "new") };
    api.mockResolvedValue(Response.json(fresh));

    const response = await ask("/board", { access: tokenFor(0.2), refresh: tokenFor(1000) });

    expect(response.cookies.get(ACCESS)).toMatchObject({ value: fresh.access, httpOnly: true });
    expect(response.headers.get("x-middleware-request-cookie")).toContain(fresh.access);
  });

  it("sends people without one to sign in, and back again afterwards", async () => {
    const response = await ask("/check-outs?show=late");
    expect(response.headers.get("location")).toBe(
      "https://kitroom.test/sign-in?next=%2Fcheck-outs%3Fshow%3Dlate",
    );
  });

  it("tells the API that the visitor uses HTTPS, or it would refuse to answer", async () => {
    api.mockResolvedValue(Response.json({ access: tokenFor(15), refresh: tokenFor(1000) }));
    const headers = { "x-forwarded-proto": "https" };
    await ask("/board", { access: tokenFor(0.2), refresh: tokenFor(1000), headers });
    const [, options] = api.mock.calls[0] ?? [];
    expect(new Headers(options?.headers).get("x-forwarded-proto")).toBe("https");
  });

  it("ends when the API refuses to renew it", async () => {
    api.mockResolvedValue(Response.json({}, { status: 401 }));
    const response = await ask("/api/v1/assets/", { refresh: tokenFor(1000) });
    expect(response.status).toBe(401);
    expect(response.cookies.get(REFRESH)?.value).toBe("");
  });

  it.each([
    ["busy", () => Promise.resolve(new Response(null, { status: 503 }))],
    ["unreachable", () => Promise.reject(new Error("connection refused"))],
  ])("survives while the API is %s", async (_, answer) => {
    api.mockImplementation(answer);
    const response = await ask("/board", { refresh: tokenFor(1000) });
    expect(isPassedOn(response)).toBe(true);
    expect(response.cookies.get(REFRESH)).toBeUndefined();
  });

  it("isn't needed for the public pages", async () => {
    for (const path of ["/", "/sign-in", "/sign-up", "/join?token=x"]) {
      expect(isPassedOn(await ask(path))).toBe(true);
    }
  });

  it("isn't needed by customers, who don't have an account", async () => {
    for (const path of ["/shop/northlight", "/rental/token", "/practice-bank/order_1"]) {
      expect(isPassedOn(await ask(path))).toBe(true);
    }
    expect(isPassedOn(await ask("/api/v1/shop-photos/01a2/medium/"))).toBe(true);
    for (const path of ["shops/northlight/quote/", "rental-links/token/pay/"]) {
      expect(isPassedOn(await ask(`/api/v1/${path}`, { method: "POST" }))).toBe(true);
    }
  });

  it("is needed for everything that only sounds like it's for customers", async () => {
    expect((await ask("/shop")).headers.get("location")).toContain("/sign-in");
    expect((await ask("/rentals/ABC")).headers.get("location")).toContain("/sign-in");
    for (const path of ["shop/", "rentals/", "money/", "payment-account/"]) {
      expect((await ask(`/api/v1/${path}`)).status).toBe(401);
    }
  });

  it("treats a broken token as an old one", () => {
    expect(expiryOf(undefined)).toBe(0);
    expect(expiryOf("not a token")).toBe(0);
  });
});

describe("requests from other websites", () => {
  const session = { access: tokenFor(10), refresh: tokenFor(1000) };

  it.each([
    [{ "sec-fetch-site": "cross-site" }],
    [{ "sec-fetch-site": "same-site" }],
    [{ origin: "https://evil.example", host: "kitroom.test" }],
  ])("are refused: %o", async (headers) => {
    const response = await ask("/api/v1/checkouts/", { ...session, method: "POST", headers });
    expect(response.status).toBe(403);
  });

  it("are fine when they only read, because the page can't see the answer", async () => {
    const headers = { "sec-fetch-site": "cross-site" };
    expect(isPassedOn(await ask("/api/v1/assets/", { ...session, headers }))).toBe(true);
  });

  it("aren't confused with our own", async () => {
    const headers = { "sec-fetch-site": "same-origin" };
    const response = await ask("/api/v1/checkouts/", { ...session, method: "POST", headers });
    expect(isPassedOn(response)).toBe(true);
  });
});

it("allows only our own scripts, with a new nonce for every page", async () => {
  const [first, second] = await Promise.all([ask("/"), ask("/")]);
  const policy = first.headers.get("content-security-policy") ?? "";
  expect(policy).toMatch(/script-src 'self' 'nonce-[\w=]+' 'strict-dynamic'/);
  expect(policy).not.toContain("unsafe-eval");
  expect(policy).not.toBe(second.headers.get("content-security-policy"));
});
