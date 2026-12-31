import { agoText } from "@/shared/time";
import { useKitroom } from "./kitroom-context";
import { colors } from "./theme";
import { Words } from "./words";

/** Only there when it matters: what you see may have changed since. */
export function ConnectionNote() {
  const { connection, updatedAt, now } = useKitroom();
  if (connection !== "none") {
    return null;
  }
  return (
    <Words
      as="small"
      color={colors.soft}
      accessibilityLiveRegion="polite"
      style={{ paddingHorizontal: 20, paddingTop: 14 }}
    >
      {noteFor(updatedAt, now)}
    </Words>
  );
}

const RECENT = 5 * 60_000;

function noteFor(updatedAt: string | null, now: number): string {
  if (!updatedAt) {
    return "No connection. The items appear here once there's internet.";
  }
  return now - Date.parse(updatedAt) < RECENT
    ? "No connection right now."
    : `No connection. This is how things were ${agoText(updatedAt, now)}.`;
}
