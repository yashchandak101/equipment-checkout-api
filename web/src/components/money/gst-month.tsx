"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useHere, useNow } from "@/components/shell/context";
import { signed } from "@/components/shop/amounts";
import { Button } from "@/components/ui/button";
import { Field, FormError, Select } from "@/components/ui/field";
import { sayProblem } from "@/components/ui/messages";
import { cell, headCell, Nothing } from "@/components/ui/page";
import { Sideways } from "@/components/ui/sideways";
import { cx } from "@/lib/cx";
import { today } from "@/lib/days";
import { monthBefore, monthName, monthsSince } from "@/lib/months";
import { saveFile } from "@/lib/save-file";

type Sum = Schemas["GstSum"];

/** What the shop has to declare for a month, and the file for the person who does it. */
export function GstMonth() {
  const { timeZone } = useHere();
  const thisMonth = today(timeZone, useNow()).slice(0, 7);
  const [month, setMonth] = useState(monthBefore(thisMonth));
  const { data, error, isPlaceholderData } = useQuery(queries.gst(month));
  const download = useMutation({
    mutationFn: async (which: string) => {
      const call = api.GET("/api/v1/reports/gst/file/", {
        params: { query: { month: which } },
        parseAs: "blob",
      });
      saveFile((await unwrap(call)) as unknown as Blob, `GST ${monthName(which)}.xlsx`);
    },
    onError: sayProblem,
  });
  if (!data) {
    return <FormError>{error && messageOf(error)}</FormError>;
  }
  if (!data.gstin && data.invoices === 0) {
    return (
      <Nothing>
        Your shop has no GST number, so it doesn't charge GST, and there's nothing to declare. If
        you have one, add it in the{" "}
        <Link href="/shop" className="font-semibold text-ink underline underline-offset-3">
          shop settings
        </Link>
        .
      </Nothing>
    );
  }
  return (
    <div className="border-t border-rule pt-6">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <Field label="Month">
          {(control) => (
            <Select
              {...control}
              value={month}
              onChange={(event) => setMonth(event.target.value)}
              className="min-w-52"
            >
              {monthsSince(data.first_month?.slice(0, 7) ?? null, thisMonth).map((one) => (
                <option key={one} value={one}>
                  {monthName(one)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Button look="main" busy={download.isPending} onClick={() => download.mutate(month)}>
          Download for your accountant
        </Button>
      </div>
      <Sideways label="Taxes of the month" className={cx(isPlaceholderData && "opacity-60")}>
        <table className="figures w-full min-w-136">
          <thead>
            <tr>
              <th className={headCell}>What</th>
              {["Without tax", "CGST", "SGST", "IGST"].map((name) => (
                <th key={name} className={cx(headCell, "text-right")}>
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <SumRow name="To customers with a GST number" sum={data.to_companies} />
            <SumRow name="To everyone else" sum={data.to_others} />
            <SumRow name="Paid ahead, for rentals that start later" sum={data.came_in_ahead} />
            <SumRow name="Declared before, when it was paid ahead" sum={data.used_up} isLess />
            <SumRow name="To declare" sum={data.to_declare} isTotal />
          </tbody>
        </table>
      </Sideways>
      <p className="mt-4 max-w-prose text-soft">
        {month === thisMonth && "This month isn't over, so the numbers still change. "}
        The Excel file has every invoice, and the tables of GSTR-1 with the same names and columns
        as on the GST portal. Kitroom files nothing by itself, so your accountant has the last word.
      </p>
    </div>
  );
}

type RowProps = { name: string; sum: Sum; isLess?: boolean; isTotal?: boolean };

/** Nothing for what didn't happen in this month. Only the total is always there. */
function SumRow({ name, sum, isLess = false, isTotal = false }: RowProps) {
  const amounts = [sum.amount, sum.cgst, sum.sgst, sum.igst];
  if (!isTotal && amounts.every((amount) => amount === 0)) {
    return null;
  }
  return (
    <tr className={cx("border-t border-rule", isTotal && "text-base font-semibold")}>
      <th scope="row" className={cx(cell, "text-left", !isTotal && "font-normal")}>
        {name}
      </th>
      {amounts.map((amount, index) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: the columns never move.
        <td key={index} className={cx(cell, "text-right")}>
          {amount === 0 ? "" : signed(isLess ? -amount : amount)}
        </td>
      ))}
    </tr>
  );
}
