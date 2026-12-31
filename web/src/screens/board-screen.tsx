"use client";

import { useInfiniteQuery, useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { CheckOutDialog } from "@/components/actions/check-out-dialog";
import { ImportDialog } from "@/components/actions/import-dialog";
import { ItemDialog } from "@/components/actions/item-dialog";
import { ReturnDialog } from "@/components/actions/return-dialog";
import { Board, Legend, stateOf } from "@/components/board/board";
import { useHere, useNow } from "@/components/shell/context";
import { Button, buttonClass } from "@/components/ui/button";
import { DueText, ItemLink, PageHeader } from "@/components/ui/page";
import { holderOf } from "@/lib/holders";
import { dateTime } from "@/lib/time";

export function BoardScreen() {
  const { can, timeZone } = useHere();
  const now = useNow();
  const { data: board } = useSuspenseQuery(queries.board());
  const [isCheckingOut, setIsCheckingOut] = useState(false);

  if (board.items.length === 0) {
    return (
      <>
        <PageHeader
          title="Your board is empty"
          lead="Add what your company owns, and everyone sees where it is."
        />
        {can("manage_assets") && <FirstItems />}
      </>
    );
  }
  return (
    <>
      <PageHeader
        title={summaryOf(board, now)}
        actions={
          <>
            <Link href="/board/storeroom" className={buttonClass()}>
              Storeroom in 3D
            </Link>
            <Button look="main" onClick={() => setIsCheckingOut(true)}>
              Check out
            </Button>
          </>
        }
      />
      <Board board={board} now={now} timeZone={timeZone} />
      <Legend />
      {board.total > board.items.length && (
        <p className="mt-3 text-xs text-soft">
          The board shows the first {board.items.length} of {board.total} items.{" "}
          <Link href="/equipment" className="font-semibold underline underline-offset-3">
            See them all
          </Link>
        </p>
      )}
      <div className="mt-10 grid gap-x-12 gap-y-10 xl:grid-cols-3">
        {can("act_for_others") && <Late />}
        <WithYou />
        <NextBookings />
      </div>
      <CheckOutDialog open={isCheckingOut} onOpenChange={setIsCheckingOut} />
    </>
  );
}

/** The one thing to know, as a sentence. */
export function summaryOf(board: Pick<Schemas["Board"], "items">, now: number): string {
  const states = board.items.map((item) => stateOf(item, now));
  const count = (...wanted: string[]) => states.filter((state) => wanted.includes(state)).length;
  const all = states.length;
  const out = count("out", "mine", "late");
  const late = count("late");
  if (out === 0) {
    return "Nothing is out";
  }
  const start = `${out} of ${all} items ${out === 1 ? "is" : "are"} out`;
  return late ? `${start}, and ${late} ${late === 1 ? "is" : "are"} late` : `${start}, none late`;
}

function FirstItems() {
  const [open, setOpen] = useState<"item" | "import" | null>(null);
  return (
    <>
      <div className="flex flex-wrap gap-2">
        <Button look="main" onClick={() => setOpen("item")}>
          Add an item
        </Button>
        <Button onClick={() => setOpen("import")}>Import from a spreadsheet</Button>
      </div>
      <ItemDialog open={open === "item"} onOpenChange={() => setOpen(null)} />
      <ImportDialog open={open === "import"} onOpenChange={() => setOpen(null)} />
    </>
  );
}

const MOST_SHOWN = 6;

type ShortListProps<Row> = {
  title: string;
  rows: Row[] | undefined;
  empty: string;
  more: string;
  children: (row: Row) => ReactNode;
};

/** The first few rows of a longer list, with a link to the rest. */
function ShortList<Row extends { id: number }>(props: ShortListProps<Row>) {
  const { title, rows, empty, more, children } = props;
  return (
    <section>
      <h2 className="title mb-2 text-xl">{title}</h2>
      {rows?.length === 0 && <p className="border-t border-rule py-3 text-soft">{empty}</p>}
      <ul>
        {rows?.slice(0, MOST_SHOWN).map((row) => (
          <li
            key={row.id}
            className="flex items-center justify-between gap-4 border-t border-rule py-2.5"
          >
            {children(row)}
          </li>
        ))}
      </ul>
      {rows && rows.length > MOST_SHOWN && (
        <p className="border-t border-rule pt-2.5">
          <Link href={more} className="font-semibold underline underline-offset-3">
            See all of them
          </Link>
        </p>
      )}
    </section>
  );
}

function Late() {
  const { data } = useInfiniteQuery({ ...queries.checkOuts({ late: true }), select: rowsOf });
  return <Outstanding title="Late" rows={data} empty="Nothing is late." more="late" showsWho />;
}

function WithYou() {
  const { me } = useHere();
  const mine = queries.checkOuts({ open: true, employee_code: me.employee_code });
  const { data } = useInfiniteQuery({ ...mine, select: rowsOf });
  return <Outstanding title="With you" rows={data} empty="You don't have anything." more="out" />;
}

type OutstandingProps = Omit<ShortListProps<Schemas["CheckOut"]>, "children"> & {
  showsWho?: boolean;
};

function Outstanding({ showsWho, more, ...list }: OutstandingProps) {
  const now = useNow();
  const [returning, setReturning] = useState<Schemas["CheckOut"] | null>(null);
  return (
    <>
      <ShortList {...list} more={`/check-outs?show=${more}`}>
        {(row) => (
          <>
            <div className="min-w-0">
              <ItemLink item={row} />{" "}
              <span className="text-soft">{showsWho ? holderOf(row) : row.asset_name}</span>
              <DueText dueAt={row.due_at} now={now} />
            </div>
            <Button size="small" onClick={() => setReturning(row)}>
              Return
            </Button>
          </>
        )}
      </ShortList>
      <ReturnDialog checkOut={returning} onClose={() => setReturning(null)} />
    </>
  );
}

function NextBookings() {
  const { timeZone } = useHere();
  const now = useNow();
  const { data } = useInfiniteQuery({ ...queries.bookings({ status: "ACTIVE" }), select: rowsOf });
  return (
    <ShortList title="Booked next" rows={data} empty="Nothing is booked." more="/bookings">
      {(row) => (
        <>
          <div className="min-w-0">
            <ItemLink item={row} /> <span className="text-soft">{holderOf(row)}</span>
          </div>
          <span className="figures shrink-0 text-soft">
            {dateTime(row.starts_at, timeZone, now)}
          </span>
        </>
      )}
    </ShortList>
  );
}
