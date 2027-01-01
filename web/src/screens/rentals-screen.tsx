"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useDeferredValue, useState } from "react";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { StatusTag } from "@/components/renting/status";
import { useHere, useNow } from "@/components/shell/context";
import { buttonClass } from "@/components/ui/button";
import { Choices } from "@/components/ui/choices";
import { Input } from "@/components/ui/field";
import { cell, headCell, More, Nothing, PageHeader, Waiting } from "@/components/ui/page";
import { periodText, today } from "@/lib/days";
import { rupees } from "@/lib/money";
import { dateTime } from "@/lib/time";

type Status = Schemas["RentalStatus"];
type View = "all" | "pick-up" | "out" | "late" | "check" | "owes" | "over";

const VIEWS: { value: View; name: string; status: Status[]; empty: string }[] = [
  { value: "all", name: "All", status: [], empty: "Nobody has rented anything yet." },
  { value: "pick-up", name: "To be picked up", status: ["CONFIRMED"], empty: "Nobody is coming." },
  { value: "out", name: "With customers", status: ["OUT"], empty: "Everything is here." },
  { value: "late", name: "Late", status: [], empty: "Nobody is late." },
  { value: "check", name: "To be checked", status: ["BACK"], empty: "Everything is checked." },
  { value: "owes", name: "Not paid", status: [], empty: "Everyone has paid." },
  {
    value: "over",
    name: "Over",
    status: ["CLOSED", "CANCELLED", "EXPIRED"],
    empty: "No rental is over yet.",
  },
];

export function RentalsScreen() {
  const { timeZone } = useHere();
  const now = useNow();
  const [view, setView] = useState<View>("all");
  const [search, setSearch] = useState("");
  const words = useDeferredValue(search.trim());
  const { status = [], empty } = VIEWS.find(({ value }) => value === view) ?? {};
  const list = useInfiniteQuery({
    ...queries.rentals({
      ...(status.length > 0 ? { status } : {}),
      ...(view === "owes" ? { owes: true } : {}),
      ...(view === "late" ? { late: true } : {}),
      ...(words ? { search: words } : {}),
    }),
    select: rowsOf,
  });
  const isLate = (row: Schemas["RentalRow"]) =>
    row.status === "OUT" && row.last_day < today(timeZone, now);

  return (
    <>
      <PageHeader
        title="Rentals"
        lead="What customers rented, online and at the counter. Yellow means that it's your turn."
        actions={
          <Link href="/rentals/new" className={buttonClass("main")}>
            New rental
          </Link>
        }
      />
      <div className="mb-4 flex flex-wrap items-start justify-between gap-x-6">
        <Choices label="Which rentals" value={view} onChange={setView} choices={VIEWS} />
        <Input
          type="search"
          aria-label="Search rentals"
          placeholder="Name, phone or number"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          className="sm:max-w-60"
        />
      </div>
      <Waiting list={list} />
      {list.data?.length === 0 && (
        <Nothing>{words ? `Nothing matches "${words}".` : empty}</Nothing>
      )}
      {list.data && list.data.length > 0 && (
        <table className="w-full">
          <thead>
            <tr>
              <th className={headCell}>Customer</th>
              <th className={`${headCell} max-md:hidden`}>What</th>
              <th className={headCell}>When</th>
              <th className={`${headCell} text-right max-sm:hidden`}>Paid</th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((row) => (
              <tr key={row.reference} className="border-t border-rule">
                <td className={cell}>
                  <Link
                    href={`/rentals/${row.reference}`}
                    className="font-semibold underline-offset-3 hover:underline"
                  >
                    {row.customer_name}
                  </Link>
                  <span className="tag-text block text-soft">{row.reference}</span>
                  <span className="block text-soft md:hidden">{row.summary}</span>
                </td>
                <td className={`${cell} max-md:hidden`}>{row.summary}</td>
                <td className={cell}>
                  <span className="block pb-1.5">{periodText(row.first_day, row.last_day)}</span>
                  <StatusTag status={row.status} isLate={isLate(row)} isRequest={row.is_request} />
                  {isLate(row) && (
                    <span className="mt-1.5 block text-xs text-soft">
                      {row.last_contact
                        ? `Last contact ${dateTime(row.last_contact, timeZone, now)}`
                        : "Nobody has called them yet"}
                    </span>
                  )}
                </td>
                <td className={`${cell} figures text-right max-sm:hidden`}>
                  {row.paid > 0 && rupees(row.paid)}
                  {row.owed > 0 && row.status !== "HELD" && (
                    <span className="block font-semibold">{rupees(row.owed)} open</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <More list={list} />
    </>
  );
}
