import createClient, { type Client } from "openapi-fetch";
import type { paths } from "./schema";

export type Tokens = { access: string; refresh: string };

/** Where the tokens are kept. */
export type TokenBox = {
  get(): Tokens | null;
  set(tokens: Tokens | null): Promise<void>;
};

export type Api = Client<paths>;

/** A request that never ends would hold up everything behind it. */
const PATIENCE = 20_000;

/** Talks to the API as the person whose tokens are in the box, and renews them when they're old. */
export function connect(server: string, box?: TokenBox): Api {
  let renewing: Promise<void> | null = null;

  const send = (request: Request) => fetch(request, { signal: AbortSignal.timeout(PATIENCE) });

  const renew = async (tokens: Tokens): Promise<void> => {
    const answer = await send(
      new Request(`${server}/api/v1/auth/token/refresh/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh: tokens.refresh }),
      }),
    );
    if (answer.ok) {
      await box?.set((await answer.json()) as Tokens);
    } else if (answer.status === 401) {
      await box?.set(null);
    } else {
      throw new Error(`Renewing the session failed with status ${answer.status}.`);
    }
  };

  const asPerson = async (request: Request): Promise<Response> => {
    const tokens = box?.get();
    if (!tokens) {
      return send(request);
    }
    const again = request.clone();
    request.headers.set("Authorization", `Bearer ${tokens.access}`);
    const answer = await send(request);
    if (answer.status !== 401) {
      return answer;
    }
    // Several requests can find out at the same moment that the token is too old. A refresh
    // token works once, so only one of them may use it.
    if (box?.get()?.access === tokens.access) {
      renewing ??= renew(tokens).finally(() => {
        renewing = null;
      });
      await renewing;
    }
    const renewed = box?.get();
    if (!renewed) {
      return answer;
    }
    again.headers.set("Authorization", `Bearer ${renewed.access}`);
    return send(again);
  };

  return createClient<paths>({ baseUrl: server, fetch: asPerson });
}
