import type { components } from "@/api/schema";

type Tokens = Pick<components["schemas"]["SignedIn"], "access" | "refresh">;

const isHttps = (process.env.WEB_URL ?? "").startsWith("https://");
// Browsers only accept a "__Host-" cookie from this exact site, over HTTPS. So another site on
// the same domain can't plant one.
const prefix = isHttps ? "__Host-" : "";

export const ACCESS = `${prefix}kitroom-access`;
export const REFRESH = `${prefix}kitroom-refresh`;

const MINUTE = 60;
const shared = { httpOnly: true, secure: isHttps, sameSite: "lax", path: "/" } as const;

export function sessionCookies(tokens: Tokens) {
  return [
    { name: ACCESS, value: tokens.access, maxAge: 15 * MINUTE, ...shared },
    { name: REFRESH, value: tokens.refresh, maxAge: 7 * 24 * 60 * MINUTE, ...shared },
  ];
}

/**
 * When a token stops working, in milliseconds, or 0 if that can't be read. This isn't a security
 * check, because nothing here verifies the signature. The API does that on every request.
 */
export function expiryOf(token: string | undefined): number {
  try {
    const payload = token?.split(".")[1] ?? "";
    const json = atob(payload.replaceAll("-", "+").replaceAll("_", "/"));
    const { exp } = JSON.parse(json) as { exp?: unknown };
    return typeof exp === "number" ? exp * 1000 : 0;
  } catch {
    return 0;
  }
}
