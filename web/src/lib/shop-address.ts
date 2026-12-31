export type Chosen = { from?: string; until?: string; q?: string; category?: string };

/** The address holds what someone chose, so they can save it, share it, and go back. */
export function shopAddress(shop: string, { from, until, q, category }: Chosen, page = ""): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries({ from, until, q, category })) {
    if (value) {
      query.set(name, value);
    }
  }
  const text = query.toString();
  return `/shop/${shop}${page}${text && `?${text}`}`;
}
