"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { BookDialog } from "@/components/actions/book-dialog";
import { useChange } from "@/components/actions/use-change";
import { useHere, useNow } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Choices } from "@/components/ui/choices";
import { sayProblem } from "@/components/ui/messages";
import { cell, headCell, ItemLink, More, Nothing, PageHeader, Waiting } from "@/components/ui/page";
import { dateTime } from "@/lib/time";

type Status = Schemas["ReservationStatus"];
const VIEWS: { value: Status; name: string; empty: string }[] = [
  { value: "ACTIVE", name: "Coming up", empty: "Nothing is booked." },
  { value: "FULFILLED", name: "Collected", empty: "No booking was collected yet." },
  { value: "CANCELLED", name: "Cancelled", empty: "No booking was cancelled." },
  { value: "EXPIRED", name: "Not collected", empty: "Every booking was collected." },
];

export function BookingsScreen() {
  const { can, timeZone } = useHere();
  const now = useNow();
  const [status, setStatus] = useState<Status>("ACTIVE");
  const [isBooking, setIsBooking] = useState(false);
  const list = useInfiniteQuery({ ...queries.bookings({ status }), select: rowsOf });
  const seesAll = can("act_for_others");
  const cancel = useChange({
    run: (id: number) =>
      unwrap(api.POST("/api/v1/reservations/{id}/cancel/", { params: { path: { id } } })),
    success: ({ asset_tag }) => `Cancelled the booking of ${asset_tag}.`,
    onError: sayProblem,
  });

  return (
    <>
      <PageHeader
        title="Bookings"
        lead="A booked item is kept for its time. If nobody collects it within a day, it's free again."
        actions={
          <Button look="main" onClick={() => setIsBooking(true)}>
            Book
          </Button>
        }
      />
      <Choices label="Which bookings" value={status} onChange={setStatus} choices={VIEWS} />
      <Waiting list={list} />
      {list.data?.length === 0 && (
        <Nothing>{VIEWS.find(({ value }) => value === status)?.empty}</Nothing>
      )}
      {list.data && list.data.length > 0 && (
        <table className="w-full">
          <thead>
            <tr>
              <th className={headCell}>Item</th>
              {seesAll && <th className={`${headCell} max-md:hidden`}>Who</th>}
              <th className={headCell}>From</th>
              <th className={`${headCell} max-sm:hidden`}>Until</th>
              {status === "ACTIVE" && (
                <th className={headCell}>
                  <span className="sr-only">Cancel</span>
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
                  {seesAll && (
                    <span className="block text-soft md:hidden">{row.employee_name}</span>
                  )}
                </td>
                {seesAll && <td className={`${cell} max-md:hidden`}>{row.employee_name}</td>}
                <td className={`${cell} figures`}>
                  {dateTime(row.starts_at, timeZone, now)}
                  <span className="block text-soft sm:hidden">
                    to {dateTime(row.ends_at, timeZone, now)}
                  </span>
                </td>
                <td className={`${cell} figures max-sm:hidden`}>
                  {dateTime(row.ends_at, timeZone, now)}
                </td>
                {status === "ACTIVE" && (
                  <td className={`${cell} text-right`}>
                    <Button
                      size="small"
                      busy={cancel.isPending && cancel.variables === row.id}
                      onClick={() => cancel.mutate(row.id)}
                    >
                      Cancel
                    </Button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <More list={list} />
      <BookDialog open={isBooking} onOpenChange={setIsBooking} />
    </>
  );
}
