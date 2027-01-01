/** The days that someone picked last in a shop, for as long as this tab is open. */
export type Days = { from: string; until: string };

const keyOf = (shop: string) => `kitroom-days-${shop}`;

export function rememberDays(shop: string, days: Days): void {
  try {
    sessionStorage.setItem(keyOf(shop), JSON.stringify(days));
  } catch {
    // Some private windows refuse that. Then they pick the days again, and that's all.
  }
}

/** Nothing if the first one is over by now. */
export function lastDays(shop: string, today: string): Days | null {
  try {
    const days = JSON.parse(sessionStorage.getItem(keyOf(shop)) ?? "null") as Days | null;
    return days && days.from >= today ? days : null;
  } catch {
    return null;
  }
}
