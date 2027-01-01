"use client";

import { useInfiniteQuery, useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { CashBox } from "@/components/money/cash-box";
import { GstMonth } from "@/components/money/gst-month";
import { useHere, useNow } from "@/components/shell/context";
import { AmountRow, signed } from "@/components/shop/amounts";
import { Button } from "@/components/ui/button";
import { Choices } from "@/components/ui/choices";
import { sayProblem } from "@/components/ui/messages";
import { More, Nothing, PageHeader, Waiting } from "@/components/ui/page";
import { foundText } from "@/lib/cash";
import { dayText } from "@/lib/days";
import { rupees } from "@/lib/money";
import { dateTime } from "@/lib/time";

type Account = Schemas["Account"];
type View = "entries" | "cash" | "gst" | "payouts" | "mismatches";

const ACCOUNTS: Record<Account, string> = {
  cash: "In the cash box",
  provider: "At the payment provider",
  bank: "In the bank",
  receivable: "Owed by customers",
  advances: "Paid ahead, for rentals that haven't started",
  deposits: "Deposits",
  refunds: "Refunds on their way",
  cgst: "CGST to pay",
  sgst: "SGST to pay",
  igst: "IGST to pay",
  rent: "Rent",
  fees: "Late and cancellation fees",
  damages: "Damage",
  provider_cost: "The provider's charges",
  rounding: "Rounding to whole rupees",
  expenses: "Spent from the cash box",
  cash_difference: "Missing, or too much, when counting",
  owner: "Put in by the owner",
};
const GROUPS: { title: string; accounts: Account[] }[] = [
  { title: "What you have", accounts: ["cash", "bank", "provider", "receivable"] },
  {
    title: "What isn't yours",
    accounts: ["advances", "deposits", "refunds", "cgst", "sgst", "igst"],
  },
  {
    title: "What's yours",
    accounts: [
      "rent",
      "fees",
      "damages",
      "provider_cost",
      "expenses",
      "cash_difference",
      "rounding",
      "owner",
    ],
  },
];
/**
 * In the books, both sides of an entry add up to zero, so what a company owes and earns is
 * negative there. Nobody expects to see that, so here those accounts count the other way.
 */
const asPeopleCount = (account: Account, amount: number) =>
  GROUPS[0]?.accounts.includes(account) ? amount : -amount;

export function MoneyScreen() {
  const { data } = useSuspenseQuery(queries.money());
  const [view, setView] = useState<View>("entries");
  const amounts = Object.fromEntries(
    data.balances.map(({ account, amount }) => [account, amount]),
  ) as Record<Account, number>;

  return (
    <>
      <PageHeader
        title="Money"
        lead="What you have is always what isn't yours plus what is. A change that doesn't fit is never written down."
      />
      <ToGiveBack refunds={data.to_give_back} />
      <CashBox />
      <div className="mb-12 grid gap-x-12 gap-y-8 md:grid-cols-3">
        {GROUPS.map(({ title, accounts }) => {
          const shown = accounts.filter((account) => amounts[account] !== 0);
          const total = shown.reduce(
            (sum, account) => sum + asPeopleCount(account, amounts[account]),
            0,
          );
          return (
            <section key={title}>
              <h2 className="title mb-3 text-xl">{title}</h2>
              <dl className="flex flex-col gap-1.5">
                {shown.map((account) => (
                  <AmountRow key={account} name={ACCOUNTS[account]}>
                    {signed(asPeopleCount(account, amounts[account]))}
                  </AmountRow>
                ))}
                <AmountRow name="Total" isTotal>
                  {signed(total)}
                </AmountRow>
              </dl>
            </section>
          );
        })}
      </div>
      <Choices
        label="What to list"
        value={view}
        onChange={setView}
        choices={[
          { value: "entries", name: "Everything that happened" },
          { value: "cash", name: "Cash box" },
          { value: "gst", name: "For your accountant" },
          { value: "payouts", name: "Paid out to your bank" },
          {
            value: "mismatches",
            name: data.mismatches > 0 ? `Differences (${data.mismatches})` : "Differences",
          },
        ]}
      />
      {view === "entries" && <Entries />}
      {view === "cash" && <CashChanges />}
      {view === "gst" && <GstMonth />}
      {view === "payouts" && <Payouts />}
      {view === "mismatches" && <Mismatches />}
    </>
  );
}

const KINDS: Record<Schemas["EntryKind"], string> = {
  PAID: "A customer paid",
  HANDED_OVER: "Picked up, so the rent is earned",
  EXTENDED: "Kept for longer",
  SETTLED: "Fees at the end",
  CANCELLED: "Cancelled late",
  REFUND: "Promised back to a customer",
  REFUNDED: "Paid back to a customer",
  PAYOUT: "Arrived in the bank",
  CASH_COUNTED: "Someone counted the cash",
  CASH_MOVED: "Cash taken out, or put in",
};

/** On a day with large refunds, the provider takes money from the bank instead of sending some. */
const isPaidToProvider = ({ kind, postings }: Schemas["Entry"]) =>
  kind === "PAYOUT" && postings.some(({ account, amount }) => account === "bank" && amount < 0);

function Entries() {
  const { timeZone } = useHere();
  const now = useNow();
  const list = useInfiniteQuery({ ...queries.entries(), select: rowsOf });
  return (
    <>
      <Waiting list={list} />
      {list.data?.length === 0 && <Nothing>No money has moved yet.</Nothing>}
      <ul>
        {list.data?.map((entry) => (
          <Row
            key={entry.id}
            title={
              isPaidToProvider(entry) ? "Paid to the provider, for refunds" : KINDS[entry.kind]
            }
            details={
              <>
                {dateTime(entry.created_at, timeZone, now)}
                {entry.rental && (
                  <>
                    {", "}
                    <Link
                      href={`/rentals/${entry.rental}`}
                      className="tag-text text-ink underline underline-offset-3"
                    >
                      {entry.rental}
                    </Link>
                  </>
                )}
              </>
            }
          >
            <dl className="flex flex-col gap-1">
              {entry.postings.map(({ account, amount }) => (
                <AmountRow key={account} name={ACCOUNTS[account]}>
                  {asPeopleCount(account, amount) > 0 && "+"}
                  {signed(asPeopleCount(account, amount))}
                </AmountRow>
              ))}
            </dl>
          </Row>
        ))}
      </ul>
      <More list={list} />
    </>
  );
}

/** Customers who wait for their money, because no program can take it out of a cash box. */
function ToGiveBack({ refunds }: { refunds: Schemas["ToGiveBack"][] }) {
  const { timeZone } = useHere();
  const now = useNow();
  if (refunds.length === 0) {
    return null;
  }
  return (
    <section aria-labelledby="to-give-back" className="mb-8 rounded-lg bg-late-wash p-5 sm:p-6">
      <h2 id="to-give-back" className="title text-xl">
        Still to give back
      </h2>
      <ul className="mt-3">
        {refunds.map((refund) => (
          <li
            key={refund.id}
            className="flex justify-between gap-6 border-t border-[#e9b8ac] py-2.5 first:border-t-0"
          >
            <span>
              <Link
                href={`/rentals/${refund.rental}`}
                className="font-semibold underline underline-offset-3"
              >
                {refund.customer_name}
              </Link>
              <span className="block">
                {refund.status === "FAILED" ? "The bank refused it, " : "Since "}
                {dateTime(refund.created_at, timeZone, now)}
              </span>
            </span>
            <span className="figures font-semibold">{rupees(refund.amount)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

const CASH: Record<Schemas["CashChangeKind"], (amount: number) => string> = {
  COUNTED: (amount) => `Counted, and ${foundText(amount)}`,
  BANK: (amount) => (amount < 0 ? "Taken to the bank" : "Put in from the bank"),
  OWNER: (amount) => (amount < 0 ? "Taken by the owner" : "Put in by the owner"),
  SPENT: () => "Spent",
};

function CashChanges() {
  const { timeZone } = useHere();
  const now = useNow();
  const list = useInfiniteQuery({ ...queries.cashChanges(), select: rowsOf });
  return (
    <>
      <Waiting list={list} />
      {list.data?.length === 0 && (
        <Nothing>
          Nobody has counted the cash yet. At the end of a day, count what's in the box. Then you
          know on the same day if something is missing.
        </Nothing>
      )}
      <ul>
        {list.data?.map((change) => (
          <Row
            key={change.id}
            title={CASH[change.kind](change.amount)}
            details={`${dateTime(change.at, timeZone, now)}, ${change.by}`}
          >
            {change.note && <p className="mb-1.5">{change.note}</p>}
            <dl className="flex flex-col gap-1">
              {change.kind !== "COUNTED" && (
                <AmountRow name="Cash box">{signed(change.amount)}</AmountRow>
              )}
              <AmountRow name="In the box after that">{rupees(change.left)}</AmountRow>
            </dl>
          </Row>
        ))}
      </ul>
      <More list={list} />
    </>
  );
}

function Payouts() {
  const list = useInfiniteQuery({ ...queries.payouts(), select: rowsOf });
  return (
    <>
      <Waiting list={list} />
      {list.data?.length === 0 && (
        <Nothing>
          The provider sends what it collected to your bank every day. It shows up here in the night
          after.
        </Nothing>
      )}
      <ul>
        {list.data?.map((payout) => (
          <Row key={payout.id} title={dayText(payout.paid_on)} details={payout.payout_number}>
            <dl className="flex flex-col gap-1">
              <AmountRow name="Arrived">{rupees(payout.amount)}</AmountRow>
              <AmountRow name="The provider's charges">{rupees(payout.charges)}</AmountRow>
            </dl>
          </Row>
        ))}
      </ul>
      <More list={list} />
    </>
  );
}

const DIFFERENCES: Record<Schemas["MismatchKind"], string> = {
  UNKNOWN_HERE: "The provider has it, and we don't",
  UNKNOWN_THERE: "We have it, and it never reached the bank",
  OTHER_AMOUNT: "The amounts are different",
};

function Mismatches() {
  const list = useInfiniteQuery({ ...queries.mismatches(), select: rowsOf });
  const solve = useChange({
    run: (id: number) =>
      unwrap(api.POST("/api/v1/money/mismatches/{id}/solve/", { params: { path: { id } } })),
    success: ({ number }) => `Noted that ${number} is in order.`,
    onError: sayProblem,
  });
  return (
    <>
      <Waiting list={list} />
      {list.data?.length === 0 && (
        <Nothing>
          Every night, Kitroom compares the provider's report with its own books. They agree.
        </Nothing>
      )}
      <ul>
        {list.data?.map((row) => (
          <Row key={row.id} title={DIFFERENCES[row.kind]} details={row.number}>
            <dl className="mb-3 flex flex-col gap-1">
              <AmountRow name="Here">{row.ours === null ? "Nothing" : rupees(row.ours)}</AmountRow>
              <AmountRow name="At the provider">
                {row.theirs === null ? "Nothing" : rupees(row.theirs)}
              </AmountRow>
            </dl>
            {row.solved_at ? (
              <p className="text-soft">In order</p>
            ) : (
              <Button size="small" onClick={() => solve.mutate(row.id)}>
                It's in order now
              </Button>
            )}
          </Row>
        ))}
      </ul>
      <More list={list} />
    </>
  );
}

type RowProps = { title: string; details: ReactNode; children: ReactNode };

function Row({ title, details, children }: RowProps) {
  return (
    <li className="grid gap-x-10 gap-y-2 border-t border-rule py-4 md:grid-cols-[1fr_1.2fr]">
      <div>
        <p className="font-semibold">{title}</p>
        <p className="figures text-soft">{details}</p>
      </div>
      <div>{children}</div>
    </li>
  );
}
