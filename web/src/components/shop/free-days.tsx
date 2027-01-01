import type { Schemas } from "@/api/queries";
import { cx } from "@/lib/cx";
import { addDays, dateText, dayText } from "@/lib/days";
import { isClosed } from "@/lib/open-days";

type Props = {
  shop: Schemas["ShopFront"];
  calendar: Schemas["FreeDay"][];
  total: number;
  from: string | undefined;
  until: string | undefined;
};

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const WEEKS = 6;

/** The next six weeks, with how many are free on each day, and when nobody is at the shop. */
export function FreeDays({ shop, calendar, total, from, until }: Props) {
  const [first] = calendar;
  if (!first) {
    return null;
  }
  const free = new Map(calendar.map((row) => [row.day, row.free]));
  // JavaScript's weeks start on Sunday, and these start on Monday.
  const monday = addDays(first.day, -((new Date(first.day).getUTCDay() + 6) % 7));
  const weeks = Array.from({ length: WEEKS }, (_, week) =>
    WEEKDAYS.map((_, day) => addDays(monday, week * 7 + day)),
  );
  return (
    <table className="w-full table-fixed border-separate border-spacing-1 text-center">
      <caption className="mb-3 text-left font-semibold">How many are free</caption>
      <thead>
        <tr>
          {WEEKDAYS.map((name) => (
            <th key={name} className="pb-1 text-xs font-normal text-soft">
              {name}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {weeks.map((week) => (
          <tr key={week[0]}>
            {week.map((day) => {
              const count = free.get(day);
              if (count === undefined) {
                return <td key={day} />; // Over already, or too far away to book.
              }
              const isChosen = Boolean(from && until && day >= from && day <= until);
              const hasMonth = day === first.day || day.endsWith("-01");
              // A rental can go past a closed day. So if nothing is free then, that matters more.
              const isShut = count > 0 && isClosed(shop, day);
              return (
                <td
                  key={day}
                  className={cx(
                    "h-14 rounded-sm align-top",
                    count === 0
                      ? "bg-late-wash text-late-ink"
                      : isShut
                        ? "text-soft"
                        : count < total
                          ? "bg-[#fff4cf]"
                          : "bg-enamel",
                    isChosen && "ring-2 ring-ink",
                  )}
                >
                  <span className="block pt-1 text-xs">
                    <span className="sr-only">{dayText(day)}: </span>
                    <span aria-hidden>{hasMonth ? dateText(day) : Number(day.slice(8))}</span>
                  </span>
                  {isShut ? (
                    <span className="text-xs">closed</span>
                  ) : (
                    <span className="tag-text text-base">{count}</span>
                  )}
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
