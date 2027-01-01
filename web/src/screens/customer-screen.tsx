"use client";

import { useInfiniteQuery, useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { queries, rowsOf } from "@/api/queries";
import { CustomerDialog } from "@/components/counter/customer-dialog";
import { IdSection } from "@/components/counter/id-section";
import { historyOf } from "@/components/counter/who";
import { StatusTag } from "@/components/renting/status";
import { useHere, useNow } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { cell, headCell, More, Nothing, PageHeader, Waiting } from "@/components/ui/page";
import { periodText, today } from "@/lib/days";
import { rupees } from "@/lib/money";
import { STATES } from "@/lib/states";

export function CustomerScreen({ id }: { id: number }) {
  const { timeZone } = useHere();
  const now = useNow();
  const { data: customer } = useSuspenseQuery(queries.customer(id));
  const list = useInfiniteQuery({ ...queries.rentals({ customer: id }), select: rowsOf });
  const [isEditing, setIsEditing] = useState(false);
  const isLate = (row: { status: string; last_day: string }) =>
    row.status === "OUT" && row.last_day < today(timeZone, now);

  return (
    <>
      <p className="mb-3">
        <Link href="/customers" className="text-soft underline-offset-3 hover:underline">
          Customers
        </Link>
      </p>
      <PageHeader
        title={customer.full_name}
        lead={historyOf(customer)}
        actions={<Button onClick={() => setIsEditing(true)}>Change</Button>}
      />
      {customer.is_blocked && (
        <p
          role="alert"
          className="mb-6 rounded-md bg-late-wash px-4 py-3 font-semibold text-late-ink"
        >
          You don't rent to them any more. They can't order online either.
        </p>
      )}
      <div className="grid gap-x-14 gap-y-10 lg:grid-cols-[1fr_1.8fr]">
        <section>
          <address className="flex flex-col gap-1 text-base not-italic">
            <a href={`tel:${customer.phone}`} className="underline underline-offset-3">
              {customer.phone}
            </a>
            {customer.email && (
              <a href={`mailto:${customer.email}`} className="underline underline-offset-3">
                {customer.email}
              </a>
            )}
            <span className="whitespace-pre-line">{customer.address}</span>
            <span>{STATES[customer.state]}</span>
            {customer.gstin && <span>GSTIN {customer.gstin}</span>}
          </address>
          {customer.note && (
            <p className="mt-5 rounded-md bg-enamel p-4 whitespace-pre-line">{customer.note}</p>
          )}
          <IdSection customer={customer} />
        </section>
        <section>
          <h2 className="title mb-3 text-xl">Rentals</h2>
          <Waiting list={list} />
          {list.data?.length === 0 && <Nothing>They haven't rented anything yet.</Nothing>}
          {list.data && list.data.length > 0 && (
            <table className="w-full">
              <thead>
                <tr>
                  <th className={headCell}>What</th>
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
                        {row.summary}
                      </Link>
                      <span className="tag-text block text-soft">{row.reference}</span>
                    </td>
                    <td className={cell}>
                      <span className="block pb-1.5">
                        {periodText(row.first_day, row.last_day)}
                      </span>
                      <StatusTag
                        status={row.status}
                        isLate={isLate(row)}
                        isRequest={row.is_request}
                      />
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
        </section>
      </div>
      <CustomerDialog customer={customer} open={isEditing} onClose={() => setIsEditing(false)} />
    </>
  );
}
