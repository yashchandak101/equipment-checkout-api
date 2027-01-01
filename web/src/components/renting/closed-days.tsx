"use client";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { Cross } from "@/components/ui/icons";
import { fullDateText } from "@/lib/days";
import { nationalHolidays, WEEKDAYS } from "@/lib/open-days";

/** What's in the date field already belongs to it, even if nobody pressed "Add". */
export type ClosedDays = { weekdays: number[]; holidays: string[]; next: string };
type Props = {
  value: ClosedDays;
  onChange: (value: ClosedDays) => void;
  today: string;
  problems: { closed_weekdays?: string; holidays?: string };
};

export const holidaysOf = ({ holidays, next }: ClosedDays): string[] =>
  [...new Set(next ? [...holidays, next] : holidays)].sort();

/** The days on which nobody can pick anything up or bring it back. */
export function ClosedDaysFields({ value, onChange, today, problems }: Props) {
  const { weekdays, holidays } = value;
  const toggle = (number: number) =>
    onChange({
      ...value,
      weekdays: weekdays.includes(number)
        ? weekdays.filter((one) => one !== number)
        : [...weekdays, number],
    });
  const missing = nationalHolidays(today).filter((day) => !holidays.includes(day));
  return (
    <>
      <fieldset>
        <legend className="mb-1.5 font-semibold">Closed every</legend>
        <div className="flex flex-wrap gap-x-4 gap-y-2">
          {WEEKDAYS.map((name, index) => (
            <label key={name} className="flex cursor-pointer items-center gap-1.5">
              <input
                type="checkbox"
                checked={weekdays.includes(index + 1)}
                onChange={() => toggle(index + 1)}
                className="size-4.5 accent-wall"
              />
              {name}
            </label>
          ))}
        </div>
        {problems.closed_weekdays && (
          <p className="mt-1.5 text-xs font-semibold text-late-ink">{problems.closed_weekdays}</p>
        )}
      </fieldset>
      <div>
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Closed on" error={problems.holidays}>
            {(control) => (
              <Input
                {...control}
                type="date"
                min={today}
                value={value.next}
                onChange={(event) => onChange({ ...value, next: event.target.value })}
              />
            )}
          </Field>
          <Button
            disabled={!value.next}
            onClick={() => onChange({ ...value, holidays: holidaysOf(value), next: "" })}
          >
            Add this day
          </Button>
          {missing.length > 0 && (
            <Button
              look="quiet"
              onClick={() =>
                onChange({ ...value, holidays: [...new Set([...holidays, ...missing])].sort() })
              }
            >
              Add the national holidays
            </Button>
          )}
        </div>
        {holidays.length > 0 && (
          <ul aria-label="Single days" className="mt-3 flex flex-wrap gap-2">
            {holidays.map((day) => (
              <li key={day} className="flex items-center rounded-md bg-bench pl-3">
                {fullDateText(day)}
                <button
                  type="button"
                  aria-label={`Open on ${fullDateText(day)}`}
                  onClick={() =>
                    onChange({ ...value, holidays: holidays.filter((one) => one !== day) })
                  }
                  className="grid size-8 cursor-pointer place-items-center rounded-md hover:bg-enamel"
                >
                  <Cross />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
