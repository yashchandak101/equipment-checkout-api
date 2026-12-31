import "server-only";
import { notFound } from "next/navigation";
import { cache } from "react";
import { ApiError, unwrap } from "./problem";
import { serverApi } from "./server";

/** A page and its layout both need the shop. `cache` asks for it once. */
export const loadShop = cache(async (shop: string) =>
  unwrap((await serverApi()).GET("/api/v1/shops/{shop}/", { params: { path: { shop } } })).catch(
    missing,
  ),
);

export function missing(error: unknown): never {
  if (error instanceof ApiError && error.status === 404) {
    notFound();
  }
  throw error;
}
