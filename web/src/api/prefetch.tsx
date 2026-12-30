import "server-only";
import { dehydrate, HydrationBoundary, type QueryClient } from "@tanstack/react-query";
import { notFound, redirect } from "next/navigation";
import type { ReactNode } from "react";
import { makeQueryClient } from "./client";
import { ApiError } from "./problem";
import { queriesFor } from "./queries";
import { serverApi } from "./server";

type Props = {
  /**
   * Use `fetchQuery` for what the page can't do without: its errors are shown. A failed
   * `prefetchQuery` only means that the browser asks for that part again.
   */
  load: (cache: QueryClient, queries: ReturnType<typeof queriesFor>) => Promise<unknown>[];
  children: ReactNode;
};

/** Loads what a page needs before it's sent, all at once, so it arrives complete. */
export async function Prefetched({ load, children }: Props) {
  const cache = makeQueryClient();
  const queries = queriesFor(await serverApi());
  try {
    await Promise.all(load(cache, queries));
  } catch (error) {
    explain(error);
  }
  return <HydrationBoundary state={dehydrate(cache)}>{children}</HydrationBoundary>;
}

/** Turns a refusal into the page that fits it. */
export function explain(error: unknown): never {
  if (error instanceof ApiError && error.status === 401) {
    redirect("/sign-in");
  }
  // "You may not see this" looks the same as "this doesn't exist", like in the API.
  if (error instanceof ApiError && [403, 404].includes(error.status)) {
    notFound();
  }
  throw error;
}
