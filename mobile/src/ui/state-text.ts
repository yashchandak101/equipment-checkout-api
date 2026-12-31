import type { Item } from "@/offline/changes";
import { dateTime, dueText } from "@/shared/time";

/** Where an item is, in a sentence, or in a few words for a list. */
export function stateText(
  item: Item,
  now: number,
  timezone: string,
  length: "short" | "long",
): string {
  if (item.status === "AVAILABLE") {
    return length === "short" ? "Here" : "It's here.";
  }
  if (item.status === "MAINTENANCE") {
    return length === "short" ? "Being repaired" : "It's being repaired.";
  }
  const who = item.is_mine ? "You have it" : `${item.holder ?? "Someone"} has it`;
  if (!item.due_at) {
    return length === "short" ? who : `${who}.`;
  }
  const due = dueText(item.due_at, now);
  if (length === "short") {
    return item.is_mine ? sentence(due) : `${who}, ${due}`;
  }
  return Date.parse(item.due_at) < now
    ? `${who}, and it's ${due}.`
    : `${who} until ${dateTime(item.due_at, timezone, now)}.`;
}

const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
