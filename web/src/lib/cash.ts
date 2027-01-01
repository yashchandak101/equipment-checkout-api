import { rupees, toPaise } from "./money";

/** The notes that are in use, without the ₹2,000 one that nobody gives out any more. */
export const NOTES = [500, 200, 100, 50, 20, 10] as const;
export type Note = (typeof NOTES)[number];

/** How many of each someone typed, and the coins as one amount. */
export type Counted = { notes: Partial<Record<Note, string>>; coins: string };

/** In paise. Null if one of the fields isn't a number. */
export function sumOf({ notes, coins }: Counted): number | null {
  const counts = NOTES.map((note) => (notes[note] ?? "").trim());
  const rest = coins.trim() ? toPaise(coins) : 0;
  if (rest === null || counts.some((count) => !/^\d{0,5}$/.test(count))) {
    return null;
  }
  return NOTES.reduce((sum, note, index) => sum + note * 100 * Number(counts[index]), rest);
}

/** What someone found when they counted: "₹50 were missing". */
export function foundText(difference: number): string {
  if (difference === 0) {
    return "it was right";
  }
  return difference < 0
    ? `${rupees(-difference)} ${difference === -100 ? "was" : "were"} missing`
    : `there was ${rupees(difference)} too much`;
}
