/** Months as the API writes them, such as "2026-12". */

const NAME = new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric", timeZone: "UTC" });

/** "December 2026". */
export const monthName = (month: string): string => NAME.format(Date.parse(`${month}-01`));

export function monthBefore(month: string): string {
  const [year = 0, number = 1] = month.split("-").map(Number);
  return number === 1 ? `${year - 1}-12` : `${year}-${String(number - 1).padStart(2, "0")}`;
}

const MOST = 36;

/** The newest one first, back to the first one that has something in it. */
export function monthsSince(first: string | null, newest: string): string[] {
  // The one before is always there, because that's the one that people file.
  const months = [newest, monthBefore(newest)];
  for (let next = monthBefore(months[1] ?? ""); first !== null && next >= first; ) {
    months.push(next);
    next = monthBefore(next);
    if (months.length === MOST) {
      break;
    }
  }
  return months;
}
