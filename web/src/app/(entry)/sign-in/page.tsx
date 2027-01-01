import type { Metadata } from "next";
import Link from "next/link";
import { SignInForm } from "@/components/landing/entry-forms";

export const metadata: Metadata = { title: "Sign in" };

const linkClass = "font-semibold text-ink underline underline-offset-3";

export default async function Page({ searchParams }: PageProps<"/sign-in">) {
  const { next, "new-password": hasNewPassword } = await searchParams;
  return (
    <>
      <h1 className="title mb-7 text-3xl">Sign in</h1>
      {hasNewPassword !== undefined && (
        <p role="status" className="mb-6 rounded-md bg-enamel px-3.5 py-2.5 font-semibold">
          Your new password is saved. Sign in with it.
        </p>
      )}
      <SignInForm next={typeof next === "string" ? next : ""} />
      <p className="mt-6 text-soft">
        <Link href="/forgot-password" className={linkClass}>
          I forgot my password
        </Link>
      </p>
      <p className="mt-2 text-soft">
        New here?{" "}
        <Link href="/sign-up" className={linkClass}>
          Create a company
        </Link>
      </p>
    </>
  );
}
