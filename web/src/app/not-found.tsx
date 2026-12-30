import Link from "next/link";
import { buttonClass } from "@/components/ui/button";
import { Mark } from "@/components/ui/icons";

export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col items-start justify-center gap-5 px-5">
      <Mark className="size-10" />
      <h1 className="title text-4xl">There's nothing at this address</h1>
      <Link href="/" className={buttonClass("main")}>
        Go to the start
      </Link>
    </main>
  );
}
