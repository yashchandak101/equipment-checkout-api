"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { CheckOutDialog } from "@/components/actions/check-out-dialog";
import { ReturnDialog } from "@/components/actions/return-dialog";
import { LateWarnings } from "@/components/lending/late-warnings";
import { useHere, useNow } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Choices } from "@/components/ui/choices";
import {
  cell,
  DueText,
  headCell,
  ItemLink,
  More,
  Nothing,
  PageHeader,
  Waiting,
} from "@/components/ui/page";
import { holderOf } from "@/lib/holders";
import { dateTime } from "@/lib/time";
import { filtersFor, isView, RISKY, VIEWS, type View } from "./check-out-views";

export function CheckOutsScreen() {
  const { can, me } = useHere();
  const router = useRouter();
  const asked = useSearchParams().get("show");
  const seesRisky = can("view_reports") && me.company.predicts_late;
  const view = isView(asked) ? asked : asked === RISKY && seesRisky ? RISKY : "out";
  const [isCheckingOut, setIsCheckingOut] = useState(false);
  const choices: { value: View | typeof RISKY; name: string }[] = Object.entries(VIEWS).map(
    ([value, { name }]) => ({ value: value as View, name }),
  );
  if (seesRisky) {
    choices.splice(2, 0, { value: RISKY, name: "Probably late" });
  }

  return (
    <>
      <PageHeader
        title="Check-outs"
        actions={
          <Button look="main" onClick={() => setIsCheckingOut(true)}>
            Check out
          </Button>
        }
      />
      <Choices
        label="Which check-outs"
        value={view}
        // In the address, so that this view can be linked to and the back button works.
        onChange={(next) => router.push(`/check-outs?show=${next}`, { scroll: false })}
        choices={choices}
      />
      {view === RISKY ? <LateWarnings /> : <List view={view} />}
      <CheckOutDialog open={isCheckingOut} onOpenChange={setIsCheckingOut} />
    </>
  );
}

function List({ view }: { view: View }) {
  const { can, timeZone } = useHere();
  const now = useNow();
  const list = useInfiniteQuery({ ...queries.checkOuts(filtersFor(view)), select: rowsOf });
  const [returning, setReturning] = useState<Schemas["CheckOut"] | null>(null);
  const seesAll = can("act_for_others");
  return (
    <>
      <Waiting list={list} />
      {list.data?.length === 0 && <Nothing>{VIEWS[view].empty}</Nothing>}
      {list.data && list.data.length > 0 && (
        <table className="w-full">
          <thead>
            <tr>
              <th className={headCell}>Item</th>
              {seesAll && <th className={`${headCell} max-md:hidden`}>Who</th>}
              <th className={`${headCell} max-lg:hidden`}>Taken</th>
              <th className={headCell}>{view === "returned" ? "Returned" : "Due back"}</th>
              {view !== "returned" && (
                <th className={headCell}>
                  <span className="sr-only">Return</span>
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {list.data.map((row) => (
              <tr key={row.id} className="border-t border-rule">
                <td className={cell}>
                  <ItemLink item={row} />
                  <span className="block">{row.asset_name}</span>
                  {seesAll && <span className="block text-soft md:hidden">{holderOf(row)}</span>}
                  {row.condition_note && (
                    <span className="block text-xs text-soft">{row.condition_note}</span>
                  )}
                </td>
                {seesAll && <td className={`${cell} max-md:hidden`}>{holderOf(row)}</td>}
                <td className={`${cell} figures max-lg:hidden`}>
                  {dateTime(row.checked_out_at, timeZone, now)}
                </td>
                <td className={`${cell} figures`}>
                  {dateTime(row.returned_at ?? row.due_at, timeZone, now)}
                  {!row.returned_at && <DueText dueAt={row.due_at} now={now} />}
                </td>
                {view !== "returned" && (
                  <td className={`${cell} text-right`}>
                    <Button size="small" onClick={() => setReturning(row)}>
                      Return
                    </Button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <More list={list} />
      <ReturnDialog checkOut={returning} onClose={() => setReturning(null)} />
    </>
  );
}
