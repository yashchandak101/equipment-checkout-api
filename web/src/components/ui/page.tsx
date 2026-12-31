import Link from "next/link";
import type { ReactNode } from "react";
import { cx } from "@/lib/cx";
import { dueText } from "@/lib/time";
import { Button } from "./button";

type HeaderProps = { title: string; lead?: ReactNode; actions?: ReactNode };

export function PageHeader({ title, lead, actions }: HeaderProps) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
      <div className="max-w-3xl">
        <h1 className="title text-3xl sm:text-4xl">{title}</h1>
        {lead && <p className="mt-2 max-w-2xl text-base text-soft">{lead}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

type SectionProps = { title: string; about: string; action?: ReactNode; children: ReactNode };

/** One subject on a page with settings: what it is on the left, and its form on the right. */
export function Section({ title, about, action, children }: SectionProps) {
  return (
    <section className="grid gap-x-14 gap-y-4 border-t border-rule py-8 lg:grid-cols-[17rem_minmax(0,1fr)]">
      <div>
        <h2 className="title text-xl">{title}</h2>
        <p className="mt-1.5 text-soft">{about}</p>
        {action && <div className="mt-3">{action}</div>}
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  );
}

/** What a list shows when there's nothing in it: why, and what to do next. */
export function Nothing({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-4 border-t border-rule py-10">
      <p className="max-w-md text-base text-soft">{children}</p>
      {action}
    </div>
  );
}

export const cell = "py-3 pr-4 align-top last:pr-0";
export const headCell = "py-2 pr-4 text-left text-xs font-normal text-soft last:pr-0";

type MoreProps = {
  list: { hasNextPage: boolean; isFetchingNextPage: boolean; fetchNextPage: () => unknown };
};

export function More({ list }: MoreProps) {
  return list.hasNextPage ? (
    <div className="border-t border-rule pt-4">
      <Button busy={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
        Show more
      </Button>
    </div>
  ) : null;
}

/** A list that couldn't be loaded, or is still on its way. */
export function Waiting({
  list,
}: {
  list: { isPending: boolean; isError: boolean; refetch: () => unknown };
}) {
  if (list.isError) {
    return (
      <Nothing action={<Button onClick={() => list.refetch()}>Try again</Button>}>
        This couldn't be loaded.
      </Nothing>
    );
  }
  return list.isPending ? (
    <p className="border-t border-rule py-10 text-soft" aria-live="polite">
      Loading
    </p>
  ) : null;
}

export function ItemLink({ item }: { item: { asset_id: number; asset_tag: string } }) {
  return (
    <Link
      href={`/equipment/${item.asset_id}`}
      className="tag-text whitespace-nowrap underline-offset-3 hover:underline"
    >
      {item.asset_tag}
    </Link>
  );
}

export function DueText({ dueAt, now }: { dueAt: string; now: number }) {
  const isLate = Date.parse(dueAt) < now;
  return (
    <span className={cx("block text-xs", isLate ? "font-semibold text-late-ink" : "text-soft")}>
      {dueText(dueAt, now)}
    </span>
  );
}
