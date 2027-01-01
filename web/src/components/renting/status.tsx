import type { Schemas } from "@/api/queries";
import { cx } from "@/lib/cx";

type Status = Schemas["RentalStatus"];

export const STATUS_NAMES: Record<Status, string> = {
  HELD: "Waiting for payment",
  CONFIRMED: "To be picked up",
  OUT: "With the customer",
  BACK: "To be checked",
  CLOSED: "Closed",
  CANCELLED: "Cancelled",
  EXPIRED: "Not paid",
};

const COLORS: Record<Status, string> = {
  HELD: "ring-1 ring-inset ring-[#9fb2ac]",
  CONFIRMED: "bg-tape text-ink",
  OUT: "bg-wall text-enamel",
  BACK: "bg-tape text-ink",
  CLOSED: "bg-enamel text-ink",
  CANCELLED: "text-soft ring-1 ring-inset ring-rule",
  EXPIRED: "text-soft ring-1 ring-inset ring-rule",
};

type Props = { status: Status; isLate?: boolean; isRequest?: boolean };

/** Yellow means that someone here has to do something. */
export function StatusTag({ status, isLate, isRequest }: Props) {
  const isWaiting = isRequest && status === "HELD";
  return (
    <span
      className={cx(
        "tag-text inline-block rounded-tag px-2 py-0.5 whitespace-nowrap",
        isLate ? "bg-late text-ink" : isWaiting ? COLORS.CONFIRMED : COLORS[status],
      )}
    >
      {isLate ? "Late" : isWaiting ? "Waiting for your answer" : STATUS_NAMES[status]}
    </span>
  );
}
