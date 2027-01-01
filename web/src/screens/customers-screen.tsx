"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useDeferredValue, useState } from "react";
import { queries, rowsOf } from "@/api/queries";
import { buttonClass } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { Magnifier } from "@/components/ui/icons";
import { cell, headCell, More, Nothing, PageHeader, Waiting } from "@/components/ui/page";
import { dateText } from "@/lib/days";

export function CustomersScreen() {
  const [words, setWords] = useState("");
  const search = useDeferredValue(words.trim());
  const list = useInfiniteQuery({
    ...queries.customers(search ? { search } : {}),
    select: rowsOf,
  });
  return (
    <>
      <PageHeader
        title="Customers"
        lead="Everyone who rented from you, online or at the counter."
        actions={
          <Link href="/rentals/new" className={buttonClass("main")}>
            New rental
          </Link>
        }
      />
      <search className="relative mb-4 block sm:max-w-sm">
        <span className="pointer-events-none absolute inset-y-0 left-3 grid place-items-center text-soft">
          <Magnifier />
        </span>
        <Input
          type="search"
          aria-label="Search customers"
          placeholder="Name, phone or email"
          className="pl-10"
          value={words}
          onChange={(event) => setWords(event.target.value)}
        />
      </search>
      <Waiting list={list} />
      {list.data?.length === 0 && (
        <Nothing>
          {search ? `Nobody matches "${search}".` : "Nobody has rented anything yet."}
        </Nothing>
      )}
      {list.data && list.data.length > 0 && (
        <table className="w-full">
          <thead>
            <tr>
              <th className={headCell}>Name</th>
              <th className={`${headCell} max-sm:hidden`}>Phone</th>
              <th className={`${headCell} text-right`}>Rentals</th>
              <th className={`${headCell} text-right max-md:hidden`}>Late</th>
              <th className={`${headCell} text-right max-md:hidden`}>Last one</th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((customer) => (
              <tr key={customer.id} className="border-t border-rule">
                <td className={cell}>
                  <Link
                    href={`/customers/${customer.id}`}
                    className="font-semibold underline-offset-3 hover:underline"
                  >
                    {customer.full_name}
                  </Link>
                  {customer.is_blocked && (
                    <span className="tag-text ml-3 rounded-tag bg-late px-2 py-0.5">Blocked</span>
                  )}
                  <span className="figures block text-soft sm:hidden">{customer.phone}</span>
                  <span className="block text-soft">{customer.email}</span>
                </td>
                <td className={`${cell} figures max-sm:hidden`}>{customer.phone}</td>
                <td className={`${cell} figures text-right`}>{customer.rental_count || ""}</td>
                <td className={`${cell} figures text-right max-md:hidden`}>
                  {customer.late_count || ""}
                </td>
                <td className={`${cell} figures text-right max-md:hidden`}>
                  {customer.last_rented_on && dateText(customer.last_rented_on)}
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
