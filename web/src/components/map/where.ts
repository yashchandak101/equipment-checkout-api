import type { Schemas } from "@/api/queries";
import { distanceText, metersBetween } from "@/lib/map";
import { duration } from "@/lib/time";

export type Pin = Schemas["Pin"];
export type Zone = Schemas["Zone"];

export const ALERT_TEXT: Record<Schemas["AlertKind"], string> = {
  taken: "It's away, and nobody checked it out.",
  too_far: "It left the area where it's allowed.",
  battery: "The tracker's battery is almost empty.",
  silent: "The tracker went silent.",
};

/** The closest place where things are kept, and how far it is to its edge. */
export function nearestHome(pin: Pin, zones: Zone[]): { zone: Zone; meters: number } | null {
  const homes = zones
    .filter(({ kind }) => kind === "home")
    .map((zone) => ({ zone, meters: Math.max(metersBetween(pin, zone) - zone.radius, 0) }))
    .sort((a, b) => a.meters - b.meters);
  return homes[0] ?? null;
}

/** "At Warehouse", or "3.4 km from Warehouse". Nothing if nobody drew a place yet. */
export function whereText(pin: Pin, zones: Zone[]): string {
  const home = nearestHome(pin, zones);
  if (!home) {
    return "";
  }
  return home.meters === 0
    ? `At ${home.zone.name}`
    : `${distanceText(home.meters)} from ${home.zone.name}`;
}

/** Slower than this, it's only the tracker that isn't sure where it is. */
const WALKING = 3;

export function speedText({ speed }: Pin): string {
  return speed && speed >= WALKING ? `Moving at ${Math.round(speed)} km/h` : "Standing still";
}

/** "5 seconds ago". For a tracker, a minute is a long time. */
export function heardText(moment: string, now: number): string {
  const passed = Math.max(now - Date.parse(moment), 0);
  if (passed < 60_000) {
    const seconds = Math.max(Math.round(passed / 1000), 1);
    return `${seconds} second${seconds === 1 ? "" : "s"} ago`;
  }
  return `${duration(passed)} ago`;
}
