import type { Metadata } from "next";
import Link from "next/link";
import { SignInForm } from "@/components/landing/entry-forms";

export const metadata: Metadata = { title: "Sign in" };

export default async function Page({ searchParams }: PageProps<"/sign-in">) {
  const { next } = await searchParams;
  return (
    <>
      <h1 className="title mb-7 text-3xl">Sign in</h1>
      <SignInForm next={typeof next === "string" ? next : ""} />
      <p className="mt-6 text-soft">
        New here?{" "}
        <Link href="/sign-up" className="font-semibold text-ink underline underline-offset-3">
          Create a company
        </Link>
      </p>
    </>
  );
}
