import type { Schemas } from "@/api/queries";
import { countText } from "./count";

type Reason = Schemas["Reason"];

/** Why something will probably come back late, in words. */
export function reasonText({ clue, ...counts }: Reason): string {
  const late = counts.late ?? 0;
  const of = counts.of ?? 0;
  switch (clue) {
    case "holder_late":
      return `Brought ${late} of ${of} back late before.`;
    case "item_late":
      return `This one came back late ${late} of ${of} times.`;
    case "category_late":
      return `Things like this came back late ${late} of ${of} times.`;
    case "days":
      return `Has it for ${countText(Math.max(of, 1), "day")}.`;
    case "is_due_on_weekend":
      return "It's due on a weekend.";
    case "still_out":
      return "Most people who are on time bring things back sooner.";
    case "holding":
      return of > 0 ? `Has ${countText(of, "other thing")} too.` : "";
  }
}

/** 0.68 as "7 in 10". Nobody thinks in percent, and "68%" sounds surer than it is. */
export function outOfTen(chance: number): string {
  return `${Math.min(9, Math.max(1, Math.round(chance * 10)))} in 10`;
}
