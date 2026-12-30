"use client";

import { cx } from "@/lib/cx";

type Props<Value extends string> = {
  label: string;
  value: Value;
  onChange: (value: Value) => void;
  choices: { value: Value; name: string }[];
};

/** A few views of the same list. Exactly one is on. */
export function Choices<Value extends string>({ label, value, onChange, choices }: Props<Value>) {
  return (
    <fieldset aria-label={label} className="mb-4 flex flex-wrap gap-1">
      {choices.map((choice) => (
        <button
          key={choice.value}
          type="button"
          aria-pressed={choice.value === value}
          onClick={() => onChange(choice.value)}
          className={cx(
            "cursor-pointer rounded-md px-3 py-1.5",
            choice.value === value
              ? "bg-ink font-semibold text-white"
              : "text-soft hover:bg-enamel hover:text-ink",
          )}
        >
          {choice.name}
        </button>
      ))}
    </fieldset>
  );
}
