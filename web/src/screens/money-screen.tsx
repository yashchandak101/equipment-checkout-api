"use client";

import { useInfiniteQuery, useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { useHere, useNow } from "@/components/shell/context";
import { AmountRow } from "@/components/shop/amounts";
import { Button } from "@/components/ui/button";
import { Choices } from "@/components/ui/choices";
import { sayProblem } from "@/components/ui/messages";
import { More, Nothing, PageHeader, Waiting } from "@/components/ui/page";
import { dayText } from "@/lib/days";
import { rupees } from "@/lib/money";
import { dateTime } from "@/lib/time";

type Account = Schemas["Account"];
type View = "entries" | "payouts" | "mismatches";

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
};
const GROUPS: { title: string; accounts: Account[] }[] = [
  { title: "What you have", accounts: ["cash", "bank", "provider", "receivable"] },
  {
    title: "What isn't yours",
    accounts: ["advances", "deposits", "refunds", "cgst", "sgst", "igst"],
  },
  {
    title: "What you earned",
    accounts: ["rent", "fees", "damages", "provider_cost", "rounding"],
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
        lead="What you have is always what isn't yours plus what you earned. A change that doesn't fit is never written down."
      />
      {data.refunds_failed > 0 && (
        <p role="alert" className="mb-6 rounded-md bg-late-wash px-4 py-3 text-late-ink">
          {data.refunds_failed === 1 ? "A refund" : `${data.refunds_failed} refunds`} couldn't be
          paid. Look at the rentals and pay it back by hand.
        </p>
      )}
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
                    {rupees(asPeopleCount(account, amounts[account]))}
                  </AmountRow>
                ))}
                <AmountRow name="Total" isTotal>
                  {rupees(total)}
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
          { value: "payouts", name: "Paid out to your bank" },
          {
            value: "mismatches",
            name: data.mismatches > 0 ? `Differences (${data.mismatches})` : "Differences",
          },
        ]}
      />
      {view === "entries" && <Entries />}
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
};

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
            title={KINDS[entry.kind]}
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
                  {rupees(asPeopleCount(account, amount))}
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
