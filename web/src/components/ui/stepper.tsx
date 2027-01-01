import { cx } from "@/lib/cx";

type Props = {
  label: string;
  value: number;
  /** Null when nobody knows yet how many there are. */
  most: number | null;
  onChange: (value: number) => void;
};

const step = "grid size-10 cursor-pointer place-items-center text-lg hover:bg-bench";

/** One more, or one less. At zero, it's up to the page what to show instead. */
export function Stepper({ label, value, most, onChange }: Props) {
  return (
    <fieldset
      aria-label={label}
      className="flex shrink-0 items-center overflow-hidden rounded-md bg-paper ring-1 ring-[#9fb2ac] ring-inset"
    >
      <button
        type="button"
        aria-label="One less"
        onClick={() => onChange(value - 1)}
        className={step}
      >
        −
      </button>
      <output className="figures w-8 text-center font-semibold">{value}</output>
      <button
        type="button"
        aria-label="One more"
        disabled={most !== null && value >= most}
        onClick={() => onChange(value + 1)}
        className={cx(step, "disabled:cursor-default disabled:opacity-40")}
      >
        +
      </button>
    </fieldset>
  );
}
