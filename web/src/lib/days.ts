/**
 * Days as the shop counts them, written like "2027-01-31". They're only names of days, without a
 * time or a time zone, so all of this counts in UTC.
 */
const DAY = 24 * 60 * 60 * 1000;

export function today(timeZone: string, now: number = Date.now()): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(now);
}

export const isDay = (text: string | undefined): text is string =>
  text !== undefined && /^\d{4}-\d{2}-\d{2}$/.test(text) && !Number.isNaN(Date.parse(text));

export function addDays(day: string, count: number): string {
  return new Date(Date.parse(day) + count * DAY).toISOString().slice(0, 10);
}

/** Both days count, like in the prices: from Monday to Wednesday is three days. */
export const countDays = (first: string, last: string): number =>
  Math.round((Date.parse(last) - Date.parse(first)) / DAY) + 1;

const DATE = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });
const WEEKDAY = new Intl.DateTimeFormat("en-IN", { weekday: "short", timeZone: "UTC" });

/** "31 Jan". */
export const dateText = (day: string): string => DATE.format(Date.parse(day));

const FULL = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "UTC" });

/** "31 Jan 2027". */
export const fullDateText = (day: string): string => FULL.format(Date.parse(day));

/** "Sun, 31 Jan". */
export const dayText = (day: string): string =>
  `${WEEKDAY.format(Date.parse(day))}, ${dateText(day)}`;

export function periodText(first: string, last: string): string {
  return first === last ? dayText(first) : `${dayText(first)} to ${dayText(last)}`;
}

export const daysText = (count: number): string => (count === 1 ? "1 day" : `${count} days`);

/** "10:00:00" as "10 am". */
export function hourText(time: string): string {
  const [hour = 0, minute = 0] = time.split(":").map(Number);
  const minutes = minute ? `:${String(minute).padStart(2, "0")}` : "";
  return `${hour % 12 || 12}${minutes} ${hour < 12 ? "am" : "pm"}`;
}
