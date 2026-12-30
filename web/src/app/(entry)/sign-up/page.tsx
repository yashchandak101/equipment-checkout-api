import type { Metadata } from "next";
import Link from "next/link";
import { SignUpForm } from "@/components/landing/entry-forms";

export const metadata: Metadata = { title: "Create a company" };

export default function Page() {
  return (
    <>
      <h1 className="title text-3xl">Create a company</h1>
      <p className="mt-2 mb-7 text-base text-soft">
        You'll be its owner. Then add your equipment and invite your team.
      </p>
      <SignUpForm />
      <p className="mt-6 text-soft">
        Already have an account?{" "}
        <Link href="/sign-in" className="font-semibold text-ink underline underline-offset-3">
          Sign in
        </Link>
      </p>
    </>
  );
}
