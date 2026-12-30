/**
 * Dates as people at the company read them. Everything is shown in the company's time zone, not
 * the browser's: "due at 6 pm" means 6 pm at the equipment room, wherever you are. It also means
 * that the server and the browser write the same text.
 */

const LOCALE = "en-IN";
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

export type Moment = string | number | Date;

function format(moment: Moment, timeZone: string, options: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat(LOCALE, { timeZone, ...options }).format(new Date(moment));
}

/** "31 Dec, 6:00 pm". The year is only there when it's not obvious. */
export function dateTime(moment: Moment, timeZone: string, now: Moment = Date.now()): string {
  const distance = Math.abs(new Date(moment).getTime() - new Date(now).getTime());
  const date = format(moment, timeZone, {
    day: "numeric",
    month: "short",
    ...(distance > 180 * DAY ? { year: "numeric" } : {}),
  });
  return `${date}, ${clock(moment, timeZone)}`;
}

export function clock(moment: Moment, timeZone: string): string {
  return format(moment, timeZone, { hour: "numeric", minute: "2-digit" }).replace(/\s/g, " ");
}

export function day(moment: Moment, timeZone: string): string {
  return format(moment, timeZone, { weekday: "short", day: "numeric", month: "short" });
}

/** "3 days", "5 hours", "1 minute": the largest unit that fits, rounded down. */
export function duration(milliseconds: number): string {
  const size = Math.abs(milliseconds);
  const [amount, unit] =
    size >= DAY
      ? [size / DAY, "day"]
      : size >= HOUR
        ? [size / HOUR, "hour"]
        : [Math.max(size / MINUTE, 1), "minute"];
  const whole = Math.floor(amount);
  return `${whole} ${unit}${whole === 1 ? "" : "s"}`;
}

/** "3 days late", or "due in 5 hours". */
export function dueText(dueAt: Moment, now: Moment): string {
  const left = new Date(dueAt).getTime() - new Date(now).getTime();
  return left < 0 ? `${duration(left)} late` : `due in ${duration(left)}`;
}

export function agoText(moment: Moment, now: Moment): string {
  const passed = new Date(now).getTime() - new Date(moment).getTime();
  return passed < MINUTE ? "just now" : `${duration(passed)} ago`;
}

/** The value of a date and time field, such as "2026-12-31T18:00", in the company's zone. */
export function toFieldValue(moment: Moment, timeZone: string): string {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-CA", {
      timeZone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(new Date(moment))
      .map(({ type, value }) => [type, value]),
  );
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}

/** The moment that a field's value means in the company's zone, or null if it's incomplete. */
export function fromFieldValue(value: string, timeZone: string): Date | null {
  const asIfUtc = Date.parse(`${value}Z`);
  if (Number.isNaN(asIfUtc)) {
    return null;
  }
  // How far ahead of UTC the zone's clocks are depends on the moment, which is what we're looking
  // for. The first guess can be on the wrong side of a clock change, so correct it once.
  const guess = asIfUtc - clocksAhead(asIfUtc, timeZone);
  return new Date(asIfUtc - clocksAhead(guess, timeZone));
}

function clocksAhead(moment: number, timeZone: string): number {
  return Date.parse(`${toFieldValue(moment, timeZone)}Z`) - Math.floor(moment / MINUTE) * MINUTE;
}

/** Return times that people usually mean: this evening, tomorrow evening and so on. */
export function usualDueTimes(now: Moment, timeZone: string): { label: string; value: string }[] {
  const evening = (days: number) =>
    `${toFieldValue(new Date(now).getTime() + days * DAY, timeZone).slice(0, 10)}T18:00`;
  const choices = [
    { label: "Today, 6 pm", value: evening(0) },
    { label: "Tomorrow, 6 pm", value: evening(1) },
    { label: "In 3 days", value: evening(3) },
    { label: "In a week", value: evening(7) },
  ];
  const soon = toFieldValue(new Date(now).getTime() + HOUR, timeZone);
  return choices.filter(({ value }) => value > soon);
}
