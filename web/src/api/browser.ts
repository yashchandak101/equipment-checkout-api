import createClient from "openapi-fetch";
import type { paths } from "./schema";

/**
 * The API as the browser sees it. Requests go to this app's own address, which adds the access
 * token on the way. So no script on the page can ever read a token.
 */
export const api = createClient<paths>({
  baseUrl: typeof window === "undefined" ? "http://localhost" : window.location.origin,
});

export type Api = typeof api;
