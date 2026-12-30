import Link from "next/link";
import type { ReactNode } from "react";
import { Mark } from "@/components/ui/icons";

export default function EntryLayout({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,34rem)_1fr]">
      <main className="flex flex-col bg-paper px-5 py-6 sm:px-14 sm:py-10">
        <Link href="/" className="flex items-center gap-2.5 self-start">
          <Mark className="size-8" />
          <span className="title text-xl">Kitroom</span>
        </Link>
        <div className="my-auto py-12">{children}</div>
      </main>
      <div aria-hidden="true" className="pegboard max-lg:hidden" />
    </div>
  );
}
