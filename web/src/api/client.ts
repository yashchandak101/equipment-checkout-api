import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import { ApiError } from "./problem";

function signInAgain(error: unknown): void {
  if (error instanceof ApiError && error.status === 401 && typeof window !== "undefined") {
    const here = window.location.pathname + window.location.search;
    window.location.assign(`/sign-in?next=${encodeURIComponent(here)}`);
  }
}

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({ onError: signInAgain }),
    mutationCache: new MutationCache({ onError: signInAgain }),
    defaultOptions: {
      queries: {
        // Live updates say when something changed, so there's no need to ask often.
        staleTime: 30_000,
        // When the API says no, asking again won't help. When it can't be reached, it might.
        retry: (attempts, error) =>
          attempts < 2 && !(error instanceof ApiError && error.status < 500),
      },
    },
  });
}
