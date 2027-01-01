"use client";

import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { queries, type ReportDays, type Schemas } from "@/api/queries";
import { MonthChart } from "@/components/charts/month-chart";
import { DownloadButton } from "@/components/reports/download-button";
import { HoursBoard } from "@/components/reports/hours-board";
import { Meters } from "@/components/reports/meters";
import { useHere } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Choices } from "@/components/ui/choices";
import { cell, headCell, PageHeader, Waiting } from "@/components/ui/page";
import { longMonth, percent, shortRupees } from "@/lib/chart";
import { cx } from "@/lib/cx";
import { daysText } from "@/lib/days";
import { rupees } from "@/lib/money";
import { clock, day } from "@/lib/time";

type Month = Schemas["Month"];

const PERIODS: { value: `${ReportDays}`; name: string }[] = [
  { value: "30", name: "30 days" },
  { value: "90", name: "90 days" },
  { value: "365", name: "12 months" },
];

export function ReportsScreen() {
  const { timeZone, can } = useHere();
  const { data } = useSuspenseQuery(queries.monthReport());
  const [period, setPeriod] = useState<`${ReportDays}`>("90");
  const days = Number(period) as ReportDays;
  const use = useQuery(queries.usageReport(days));

  return (
    <>
      <PageHeader
        title="Reports"
        lead="What gets used, what comes back late, and what earns."
        actions={<DownloadButton days={days} />}
      />
      <Months months={data.months} />
      <div className="mt-14 mb-6 border-t border-rule pt-6">
        <Choices
          label="Which days to count"
          value={period}
          onChange={setPeriod}
          choices={PERIODS}
        />
      </div>
      {use.data ? (
        <div className={cx("transition-opacity", use.isPlaceholderData && "opacity-50")}>
          <Use report={use.data} />
        </div>
      ) : (
        <Waiting list={use} />
      )}
      {can("manage_rentals") && <Products days={days} />}
      <EveryMonth />
      <p className="mt-10 text-xs text-soft">
        Counted at {clock(data.counted_at, timeZone)}. The numbers are at most ten minutes old.
      </p>
    </>
  );
}

function Months({ months }: { months: Month[] }) {
  const now = months.at(-1);
  if (!now) {
    return null;
  }
  const name = longMonth(now.month).split(" ")[0];
  const lateShare = ({ late, returned }: Month) => (returned ? late / returned : 0);
  const earned = ({ rent, fees }: Month) => (rent ?? 0) + (fees ?? 0);
  const hasIncome = months.some((month) => earned(month) > 0);
  return (
    <section aria-label="Month by month">
      <div className="grid gap-x-10 gap-y-12 md:grid-cols-2 xl:grid-cols-3">
        <MonthChart
          title="Taken"
          about={`${now.taken.toLocaleString("en-IN")} so far in ${name}.`}
          look="columns"
          axis={(value) => value.toLocaleString("en-IN")}
          months={months.map((month) => ({
            month: month.month,
            value: month.taken,
            text: `${month.taken.toLocaleString("en-IN")} taken`,
          }))}
        />
        <MonthChart
          title="Brought back late"
          about={
            now.returned
              ? `Of the ${now.returned.toLocaleString("en-IN")} that came back in ${name}, ${now.late.toLocaleString("en-IN")} ${now.late === 1 ? "was" : "were"} late.`
              : `Nothing has come back in ${name} yet.`
          }
          look="line"
          axis={percent}
          months={months.map((month) => ({
            month: month.month,
            value: lateShare(month),
            text: `${percent(lateShare(month))} late: ${month.late} of ${month.returned}`,
          }))}
        />
        {hasIncome && (
          <MonthChart
            title="Earned"
            about={`${rupees(earned(now))} so far in ${name}, without tax and deposits.`}
            look="columns"
            axis={shortRupees}
            months={months.map((month) => ({
              month: month.month,
              value: earned(month),
              text: `${rupees(month.rent ?? 0)} rent and ${rupees(month.fees ?? 0)} fees`,
            }))}
          />
        )}
      </div>
      <details className="mt-6">
        <summary className="cursor-pointer text-xs text-soft">The same as a table</summary>
        <table className="figures mt-3 w-full max-w-3xl border-collapse">
          <thead>
            <tr>
              <th className={headCell}>Month</th>
              <th className={headCell}>Taken</th>
              <th className={headCell}>Brought back</th>
              <th className={headCell}>Late</th>
              {hasIncome && <th className={headCell}>Rent</th>}
              {hasIncome && <th className={headCell}>Fees</th>}
            </tr>
          </thead>
          <tbody>
            {months.map((month) => (
              <tr key={month.month} className="border-t border-rule">
                <th className={cx(cell, "text-left font-normal")}>{longMonth(month.month)}</th>
                <td className={cell}>{month.taken}</td>
                <td className={cell}>{month.returned}</td>
                <td className={cell}>{month.late}</td>
                {hasIncome && <td className={cell}>{rupees(month.rent ?? 0)}</td>}
                {hasIncome && <td className={cell}>{rupees(month.fees ?? 0)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}

function Use({ report }: { report: Schemas["UseReport"] }) {
  const { timeZone } = useHere();
  const more = report.unused_count - report.unused.length;
  return (
    <div className="grid gap-x-14 gap-y-12 lg:grid-cols-2">
      <Part title="What gets used" about="For how much of the time things were out.">
        <Meters
          rows={report.categories.map(({ category, items, checkouts, share }) => ({
            key: category,
            name: category,
            share,
            details: `${items} ${items === 1 ? "item" : "items"}, taken ${checkouts} times`,
          }))}
        />
      </Part>
      <HoursBoard hours={report.hours} />
      <Part
        title="Always on the road"
        about="These are out the most. If someone often waits for one, another one may pay off."
      >
        {report.busiest.length ? (
          <Meters
            rows={report.busiest.map(({ id, asset_tag, name, share }) => ({
              key: id,
              name: <ItemName id={id} tag={asset_tag} name={name} />,
              share,
            }))}
          />
        ) : (
          <p className="text-soft">Nothing was taken in this time.</p>
        )}
      </Part>
      <Part
        title="Gathering dust"
        about="Nobody took these in this time. You could sell them, or rent them out."
      >
        {report.unused.length ? (
          <ul>
            {report.unused.map(({ id, asset_tag, name, last_used }) => (
              <li
                key={id}
                className="flex items-baseline justify-between gap-4 border-b border-rule py-2 first:pt-0"
              >
                <ItemName id={id} tag={asset_tag} name={name} />
                <span className="shrink-0 text-xs text-soft">
                  {last_used ? `Last used ${day(last_used, timeZone)}` : "Never used"}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-soft">Everything was taken at least once.</p>
        )}
        {more > 0 && <p className="mt-3 text-xs text-soft">{more} more are in the Excel file.</p>}
      </Part>
    </div>
  );
}

function Part({ title, about, children }: { title: string; about: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="title text-lg">{title}</h2>
      <p className="mb-4 text-xs text-soft">{about}</p>
      {children}
    </section>
  );
}

function ItemName({ id, tag, name }: { id: number; tag: string; name: string }) {
  return (
    <span className="block min-w-0 truncate">
      <Link href={`/equipment/${id}`} className="underline-offset-3 hover:underline">
        <span className="tag-text">{tag}</span> {name}
      </Link>
    </span>
  );
}

const FEW = 8;
/** Phones don't have room for these columns. */
const wide = "hidden text-right sm:table-cell";

function Products({ days }: { days: ReportDays }) {
  const { data } = useQuery(queries.productReport(days));
  const [showsAll, setShowsAll] = useState(false);
  if (!data?.products.length) {
    return null;
  }
  const shown = showsAll ? data.products : data.products.slice(0, FEW);
  return (
    <section className="mt-14">
      <h2 className="title text-lg">What earns</h2>
      <p className="mb-4 text-xs text-soft">
        Rent from customers, without tax. On a day with none left, one more could have earned
        something.
      </p>
      <table className="figures w-full border-collapse">
        <thead>
          <tr>
            <th className={headCell}>Product</th>
            <th className={cx(headCell, "text-right")}>Rent</th>
            <th className={cx(headCell, "text-right")}>None left on</th>
            <th className={cx(headCell, wide)}>Rentals</th>
            <th className={cx(headCell, wide)}>You have</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((product) => (
            <tr key={product.product_id} className="border-t border-rule">
              <th className={cx(cell, "text-left font-semibold")}>{product.product}</th>
              <td className={cx(cell, "text-right")}>{rupees(product.rent)}</td>
              <td className={cx(cell, "text-right")}>
                {product.days_all_out ? daysText(product.days_all_out) : "Never"}
              </td>
              <td className={cx(cell, wide)}>{product.rentals}</td>
              <td className={cx(cell, wide)}>{product.items}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {shown.length < data.products.length && (
        <Button className="mt-4" onClick={() => setShowsAll(true)}>
          Show all {data.products.length} products
        </Button>
      )}
      {data.kits.length > 0 && (
        <>
          <h3 className="mt-8 font-semibold">Kits</h3>
          <p className="text-xs text-soft">
            Above, their rent counts for the things in them, by what those cost one by one.
          </p>
          <ul className="mt-2 max-w-md border-b border-rule">
            {data.kits.map(({ kit, rentals, rent }) => (
              <li key={kit} className="flex justify-between gap-4 border-t border-rule py-2">
                <span>
                  {kit}
                  <span className="text-soft">, {rentals === 1 ? "once" : `${rentals} times`}</span>
                </span>
                <span className="figures">{rupees(rent)}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function EveryMonth() {
  const { me, can } = useHere();
  const { data } = useQuery(queries.workbooks());
  const files = data?.results.filter(({ month, url }) => month && url) ?? [];
  const canSwitchOn = can("manage_company") && !me.company.monthly_report;
  if (!files.length && !canSwitchOn) {
    return null;
  }
  return (
    <section className="mt-14">
      <h2 className="title text-lg">Every month</h2>
      {files.length ? (
        <ul className="mt-3 flex flex-col gap-1.5">
          {files.map(({ id, month, url }) => (
            <li key={id}>
              <a href={url ?? ""} className="underline underline-offset-3">
                {month && longMonth(month)}
              </a>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-1 text-soft">
          You can get the numbers by email on the first of every month. Switch that on in the{" "}
          <Link href="/settings" className="text-ink underline underline-offset-3">
            settings
          </Link>
          .
        </p>
      )}
    </section>
  );
}
