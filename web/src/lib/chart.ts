/** The top of an axis: the next number that people like to read, such as 10, 20, 25 or 50. */
export function roundUp(value: number): number {
  if (value <= 0) {
    return 1;
  }
  const size = 10 ** Math.floor(Math.log10(value));
  const step = [1, 2, 2.5, 4, 5, 10].find((candidate) => candidate * size >= value) ?? 10;
  // Without this, 0.1 * 3 would be 0.30000000000000004.
  return Number((step * size).toPrecision(3));
}

const MONTH = new Intl.DateTimeFormat("en-IN", { month: "short", timeZone: "UTC" });
const FULL_MONTH = new Intl.DateTimeFormat("en-IN", {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});

/** A month is written like its first day: "2026-12-01". */
export const shortMonth = (month: string): string => MONTH.format(Date.parse(month)).slice(0, 3);
export const longMonth = (month: string): string => FULL_MONTH.format(Date.parse(month));

/** 0.124 as "12%". A little is never shown as nothing. */
export function percent(share: number): string {
  if (share > 0 && share < 0.005) {
    return "<1%";
  }
  return `${Math.round(share * 100)}%`;
}

const SHORT_RUPEES = new Intl.NumberFormat("en-IN", {
  notation: "compact",
  maximumFractionDigits: 1,
});

/** For an axis: "₹1.5L" for one and a half lakh rupees. */
export const shortRupees = (paise: number): string => `₹${SHORT_RUPEES.format(paise / 100)}`;

export const WEEKDAYS = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];

/** 9 as "9 am". */
export const hourName = (hour: number): string => `${hour % 12 || 12} ${hour < 12 ? "am" : "pm"}`;

export type BusyHour = { weekday: number; hour: number; taken: number; returned: number };

/** From when to when to draw a day. Usual working hours, and longer if something happened. */
export function openingHours(hours: BusyHour[]): number[] {
  const seen = hours.map(({ hour }) => hour);
  const first = Math.min(8, ...seen);
  const last = Math.max(18, ...seen);
  return Array.from({ length: last - first + 1 }, (_, index) => first + index);
}
