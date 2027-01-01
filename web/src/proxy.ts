import { type NextRequest, NextResponse } from "next/server";
import { env } from "@/lib/env";
import { ACCESS, expiryOf, REFRESH, sessionCookies } from "@/session/cookies";

/**
 * Runs before every page and API request. It keeps the session fresh, sends people without one
 * to the sign-in page, and refuses requests that another website made.
 */
export async function proxy(request: NextRequest): Promise<NextResponse> {
  const { pathname, search } = request.nextUrl;
  const isApi = pathname.startsWith("/api/");
  if (isApi && isFromAnotherSite(request)) {
    return refusal(403, "cross_site", "This request came from another website.");
  }

  const session = await freshSession(request);
  if (session === "ended" && !(isApi ? isPublicApi(pathname) : isPublic(pathname))) {
    if (isApi) {
      return forget(refusal(401, "signed_out", "Your session has ended. Sign in again."));
    }
    const signIn = new URL("/sign-in", request.url);
    signIn.searchParams.set("next", pathname + search);
    return forget(NextResponse.redirect(signIn));
  }

  const nonce = btoa(crypto.randomUUID());
  const policy = contentPolicy(nonce, pathname.startsWith("/rental/"));
  const headers = new Headers(request.headers);
  if (Array.isArray(session)) {
    for (const { name, value } of session) {
      request.cookies.set(name, value);
    }
    headers.set("cookie", request.cookies.toString());
  }
  if (!isApi) {
    // Next.js reads the nonce from here and puts it on its own scripts.
    headers.set("Content-Security-Policy", policy);
  }
  const response = NextResponse.next({ request: { headers } });
  if (!isApi) {
    response.headers.set("Content-Security-Policy", policy);
  }
  if (Array.isArray(session)) {
    for (const cookie of session) {
      response.cookies.set(cookie);
    }
  }
  return response;
}

const PUBLIC = new Set([
  "/",
  "/sign-in",
  "/sign-up",
  "/join",
  "/phone",
  "/forgot-password",
  "/reset-password",
  "/confirm-email",
]);
/** Customers don't have an account. The shop is open to everyone, and a rental has its own link. */
const FOR_CUSTOMERS = ["/shop/", "/rental/", "/practice-bank/"];

const isPublic = (pathname: string) =>
  PUBLIC.has(pathname.replace(/(.)\/$/, "$1")) || startsWithOne(pathname, FOR_CUSTOMERS);

const API_FOR_CUSTOMERS = [
  "/api/v1/shops/",
  "/api/v1/shop-photos/",
  "/api/v1/rental-links/",
  "/api/v1/practice-bank/",
];

const isPublicApi = (pathname: string) => startsWithOne(pathname, API_FOR_CUSTOMERS);

const startsWithOne = (pathname: string, starts: string[]) =>
  starts.some((start) => pathname.startsWith(start));

type NewCookies = ReturnType<typeof sessionCookies>;

/** Gets new tokens a little before the old ones stop working, so no page has to retry. */
async function freshSession(request: NextRequest): Promise<"good" | "ended" | NewCookies> {
  const almostNow = Date.now() + 30_000;
  if (expiryOf(request.cookies.get(ACCESS)?.value) > almostNow) {
    return "good";
  }
  const refresh = request.cookies.get(REFRESH)?.value;
  if (expiryOf(refresh) <= Date.now()) {
    return "ended";
  }
  try {
    const answer = await fetch(`${env.apiUrl}/api/v1/auth/token/refresh/`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Forwarded-Proto": request.headers.get("x-forwarded-proto") ?? "http",
      },
      body: JSON.stringify({ refresh }),
      signal: AbortSignal.timeout(5000),
    });
    if (answer.ok) {
      return sessionCookies(await answer.json());
    }
    // Only "no" ends the session. If the API is busy or restarting, the next request tries again.
    return answer.status === 401 ? "ended" : "good";
  } catch {
    return "good";
  }
}

/** Cookies are already "SameSite=Lax". This also stops a page on a neighboring subdomain. */
function isFromAnotherSite(request: NextRequest): boolean {
  if (["GET", "HEAD"].includes(request.method)) {
    return false;
  }
  const site = request.headers.get("sec-fetch-site");
  if (site) {
    return site !== "same-origin";
  }
  const origin = request.headers.get("origin");
  return origin !== null && URL.parse(origin)?.host !== request.headers.get("host");
}

/** Customers pay in Razorpay's own window, so only that page may open it. */
const RAZORPAY = "https://api.razorpay.com https://checkout.razorpay.com";

function contentPolicy(nonce: string, canPay: boolean): string {
  const isDevelopment = process.env.NODE_ENV === "development";
  const live = URL.parse(env.liveUrl)?.origin ?? "";
  const photos = URL.parse(env.photosUrl)?.origin ?? "";
  const streets = URL.parse(env.streets?.url ?? "")?.origin ?? "";
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDevelopment ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    `img-src 'self' blob: data: ${photos} ${streets}`,
    `connect-src 'self' ${live} ${photos}${canPay ? " https://*.razorpay.com" : ""}`,
    `frame-src ${canPay ? RAZORPAY : "'none'"}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

/** The same shape as the API's own errors, so the pages handle both alike. */
function refusal(status: number, code: string, detail: string): NextResponse {
  return NextResponse.json({ title: "Refused", status, code, detail }, { status });
}

function forget(response: NextResponse): NextResponse {
  response.cookies.delete(ACCESS);
  response.cookies.delete(REFRESH);
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|icon.svg|health).*)"],
};
