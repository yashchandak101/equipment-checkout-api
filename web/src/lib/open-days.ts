import { addDays, dateText } from "./days";
import { listText } from "./lists";

/** When nobody is at the shop. Nobody can come then, but a rental can go past it. */
type Closed = { closed_weekdays: number[]; holidays: string[] };

/** 1 is Monday, and 7 is Sunday, like in the API. */
export const WEEKDAYS = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];
/** Customers don't have to hear about Diwali in February. */
const SOON = 60;

const weekdayOf = (day: string): number => ((new Date(day).getUTCDay() + 6) % 7) + 1;

export const isClosed = ({ closed_weekdays, holidays }: Closed, day: string): boolean =>
  closed_weekdays.includes(weekdayOf(day)) || holidays.includes(day);

export function nextOpenDay(shop: Closed, day: string): string {
  let found = day;
  while (isClosed(shop, found)) {
    found = addDays(found, 1);
  }
  return found;
}

/** "Closed on Sundays and 26 Jan." */
export function closedText({ closed_weekdays, holidays }: Closed, today: string): string {
  const soon = holidays.filter((day) => day >= today && day <= addDays(today, SOON));
  const names = [
    ...closed_weekdays.map((number) => `${WEEKDAYS[number - 1]}s`),
    ...soon.map(dateText),
  ];
  return names.length > 0 ? `Closed on ${listText(names)}.` : "";
}

/** The next Republic Day, Independence Day and Gandhi Jayanti. */
export function nationalHolidays(today: string): string[] {
  const year = Number(today.slice(0, 4));
  return ["01-26", "08-15", "10-02"]
    .map((day) => (`${year}-${day}` >= today ? `${year}-${day}` : `${year + 1}-${day}`))
    .sort();
}
