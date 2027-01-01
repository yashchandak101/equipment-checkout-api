import type { NextRequest } from "next/server";
import { ask } from "@/api/ask";
import { env } from "@/lib/env";
import { ACCESS } from "@/session/cookies";

const PASSED_ON = [
  "accept",
  "content-length",
  "content-type",
  "idempotency-key",
  "x-forwarded-for",
  // The API refuses plain HTTP on a real server, and only this says what the browser used.
  "x-forwarded-proto",
];

const PASSED_BACK = [
  "content-type",
  "content-disposition",
  "location",
  "retry-after",
  "x-request-id",
];

/**
 * Passes the browser's requests on to the API with the access token from its cookie. Bodies are
 * streamed both ways, so a large file never sits in this server's memory.
 */
async function pass(request: NextRequest): Promise<Response> {
  const { pathname, search } = request.nextUrl;
  const headers = new Headers();
  // Django ignores a body that doesn't say how long it is, so "content-length" has to be here.
  for (const name of PASSED_ON) {
    const value = request.headers.get(name);
    if (value) {
      headers.set(name, value);
    }
  }
  const token = request.cookies.get(ACCESS)?.value;
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const hasBody = !["GET", "HEAD"].includes(request.method) && request.body !== null;
  let answer: Response;
  try {
    answer = await ask(`${env.apiUrl}${pathname}${search}`, {
      method: request.method,
      headers,
      cache: "no-store",
      redirect: "manual",
      signal: request.signal,
      ...(hasBody ? { body: request.body, duplex: "half" } : {}),
    } as RequestInit);
  } catch {
    const detail = "Kitroom can't be reached right now. Try again in a moment.";
    return Response.json(
      { title: "Bad Gateway", status: 502, code: "unreachable", detail },
      { status: 502 },
    );
  }

  const passedBack = new Headers({ "Cache-Control": "no-store" });
  for (const name of PASSED_BACK) {
    const value = answer.headers.get(name);
    if (value) {
      passedBack.set(name, value);
    }
  }
  // Only for what everyone may see, such as the photos in a shop.
  const keep = answer.headers.get("cache-control");
  if (keep?.startsWith("public")) {
    passedBack.set("Cache-Control", keep);
  }
  return new Response(answer.body, { status: answer.status, headers: passedBack });
}

export { pass as DELETE, pass as GET, pass as PATCH, pass as POST, pass as PUT };
