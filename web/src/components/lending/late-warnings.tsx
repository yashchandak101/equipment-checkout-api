"use client";

import { useQuery } from "@tanstack/react-query";
import { queries, type Schemas } from "@/api/queries";
import { useHere, useNow } from "@/components/shell/context";
import { cell, DueText, headCell, ItemLink, Nothing, Waiting } from "@/components/ui/page";
import { percent } from "@/lib/chart";
import { countText } from "@/lib/count";
import { outOfTen, reasonText } from "@/lib/reasons";
import { dateTime } from "@/lib/time";

/** Whom to talk to before something is late, and why. */
export function LateWarnings() {
  const { timeZone } = useHere();
  const now = useNow();
  const list = useQuery(queries.lateWarnings());
  if (!list.data) {
    return <Waiting list={list} />;
  }
  const { checkouts, test, usual } = list.data;
  return (
    <>
      <p className="mb-5 max-w-2xl text-soft">
        These are due in the next seven days, and will probably come back late. It's only a guess,
        so use it to ask people, not to blame them.
      </p>
      {checkouts.length === 0 ? (
        <Nothing>Nothing that's due in the next seven days looks risky.</Nothing>
      ) : (
        <table className="w-full">
          <thead>
            <tr>
              <th className={headCell}>Item</th>
              <th className={`${headCell} max-md:hidden`}>Who</th>
              <th className={headCell}>Due back</th>
              <th className={headCell}>Late</th>
            </tr>
          </thead>
          <tbody>
            {checkouts.map((row) => (
              <tr key={row.id} className="border-t border-rule">
                <td className={cell}>
                  <ItemLink item={row} />
                  <span className="block">{row.asset_name}</span>
                  <span className="block md:hidden">
                    <Who row={row} />
                  </span>
                </td>
                <td className={`${cell} max-md:hidden`}>
                  <Who row={row} />
                </td>
                <td className={`${cell} figures`}>
                  {dateTime(row.due_at, timeZone, now)}
                  <DueText dueAt={row.due_at} now={now} />
                </td>
                <td className={cell}>
                  <span className="figures font-semibold whitespace-nowrap">
                    {outOfTen(row.chance)}
                  </span>
                  <ul className="text-xs text-soft">
                    {row.reasons.map((reason) => (
                      <li key={reason.clue}>{reasonText(reason)}</li>
                    ))}
                  </ul>
                  {row.next_booking && (
                    <p className="mt-1 text-xs font-semibold text-late-ink">
                      {row.next_booking.holder} {row.next_booking.is_customer && "(a customer) "}
                      needs it {dateTime(row.next_booking.starts_at, timeZone, now)}.
                    </p>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <details className="mt-8 max-w-2xl border-t border-rule pt-4">
        <summary className="cursor-pointer font-semibold">How good is this?</summary>
        <div className="mt-3 flex flex-col gap-2 text-soft">
          <Test test={test} />
          {usual !== null && <p>Of everything that was due so far, {percent(usual)} was late.</p>}
        </div>
      </details>
    </>
  );
}

function Who({ row }: { row: Schemas["LateWarning"] }) {
  const subject = encodeURIComponent(`${row.asset_name} (${row.asset_tag})`);
  return (
    <>
      <span className="block">{row.holder}</span>
      {row.email && (
        <a
          href={`mailto:${row.email}?subject=${subject}`}
          className="text-xs text-soft underline underline-offset-3 hover:text-ink"
        >
          Write an email
        </a>
      )}
    </>
  );
}

function Test({ test }: { test: Schemas["LateWarnings"]["test"] }) {
  if (!test) {
    return (
      <p>
        There isn't enough to learn from yet. So for now it only looks at how often someone was late
        before.
      </p>
    );
  }
  const marks = test.uses === "model" ? test.model : test.rule;
  return (
    <>
      <p>
        It learned from {countText(test.learned_from, "check-out")} of your company, and from nobody
        else's. Then it was tested on the {countText(test.tested_on, "next one", "next ones")},
        which it hadn't seen.
      </p>
      <p>
        It would have warned about {marks.warned.toLocaleString("en-IN")} of them, and{" "}
        {marks.right.toLocaleString("en-IN")} of those really came back late.{" "}
        {countText(test.late - marks.right, "other one", "others")} came back late without a
        warning.
      </p>
      {test.uses === "rule" && (
        <p>Nothing worked better than looking at how often someone was late before.</p>
      )}
    </>
  );
}
