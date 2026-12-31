import "server-only";
import { cookies, headers } from "next/headers";
import createClient from "openapi-fetch";
import { env } from "@/lib/env";
import { ACCESS } from "@/session/cookies";
import { ask } from "./ask";
import type { paths } from "./schema";

/** The API as this server calls it while it renders a page, signed in as whoever asked for it. */
export async function serverApi() {
  const token = (await cookies()).get(ACCESS)?.value;
  const forwarded = await forwardedHeaders();
  return createClient<paths>({
    baseUrl: env.apiUrl,
    fetch: send,
    headers: { ...forwarded, ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });
}

/** Django ignores a body that doesn't say how long it is. A text does, and a stream doesn't. */
async function send(request: Request): Promise<Response> {
  const { method, headers } = request;
  const body = (await request.text()) || undefined;
  return ask(request.url, { method, headers, cache: "no-store", ...(body && { body }) });
}

/**
 * Without these, the API would think that every visitor comes from this server's address, and
 * that nobody uses HTTPS.
 */
async function forwardedHeaders(): Promise<Record<string, string>> {
  const incoming = await headers();
  const passed: Record<string, string> = {};
  for (const name of ["x-forwarded-for", "x-forwarded-proto", "x-request-id"]) {
    const value = incoming.get(name);
    if (value) {
      passed[name] = value;
    }
  }
  return passed;
}
