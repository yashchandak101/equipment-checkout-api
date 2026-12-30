import type { Metadata } from "next";
import Link from "next/link";
import { buttonClass } from "@/components/ui/button";
import { Mark } from "@/components/ui/icons";

export const metadata: Metadata = { title: "Kitroom on your phone" };

/** For people who scan the sign-in code with the camera app instead of Kitroom. */
export default function Page() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col items-start justify-center gap-4 px-5">
      <Mark className="size-10" />
      <h1 className="title text-3xl">Scan this code with the Kitroom app</h1>
      <p className="text-base text-soft">
        The code only works inside the app. You can also use Kitroom here, in your phone's browser.
      </p>
      <Link href="/sign-in" className={buttonClass("main")}>
        Sign in here instead
      </Link>
    </main>
  );
}
